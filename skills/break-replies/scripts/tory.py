"""Tory breaks the replies: run a safe copy of an n8n workflow against fake services
that answer badly, and report which failures nobody would notice.

Usage: python3 tory.py workflow.json case.json [--report report.md] [--docker [IMAGE]]
"""
import argparse
import copy
import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Nodes that only move data around inside n8n. Everything else is treated as an
# outside service and replaced, so a node we have never heard of cannot do harm.
LOCAL_NODES = {
    "if", "switch", "filter", "set", "code", "merge", "noOp", "splitOut",
    "aggregate", "sort", "limit", "removeDuplicates", "splitInBatches",
    "summarize", "dateTime", "stopAndError", "stickyNote",
}
BREAKS = ("error_500", "rate_limit", "timeout", "empty_reply", "wrong_shape", "error_in_200")
PATIENCE = 3  # seconds a workflow waits for a reply before it gives up


def kind(node):
    """'n8n-nodes-base.httpRequest' -> 'httpRequest'."""
    return node["type"].split(".")[-1]


def is_trigger(node):
    name = kind(node).lower()
    return name.endswith("trigger") or name in ("webhook", "start")


def make_safe_copy(workflow, trigger_data, port, trigger_name=None, host="127.0.0.1"):
    """Return (copy, service node names). The copy has no credentials, no real
    addresses and a trigger that hands over made up data."""
    safe = copy.deepcopy(workflow)
    services = []
    triggers = [n for n in safe["nodes"] if is_trigger(n) and not n.get("disabled")]
    if trigger_name:
        triggers = [n for n in triggers if n["name"] == trigger_name]
    if len(triggers) != 1:
        raise ValueError(f"Need exactly one trigger, found {len(triggers)}. "
                         "Name the one to test as 'trigger_name' in the case file.")
    safe["nodes"] = [n for n in safe["nodes"] if n is triggers[0] or not is_trigger(n)]
    kept = {n["name"] for n in safe["nodes"]}
    safe["connections"] = {k: v for k, v in safe["connections"].items() if k in kept}

    for node in safe["nodes"]:
        node.pop("credentials", None)
        if node["type"].startswith("@n8n/n8n-nodes-langchain"):
            raise ValueError(f"'{node['name']}' is an AI node. Not supported yet.")
        if node is triggers[0]:
            node.update(type="n8n-nodes-base.code", typeVersion=2)
            node.pop("webhookId", None)
            node["parameters"] = {"jsCode": f"return [{{json: {json.dumps(trigger_data)}}}];"}
        elif kind(node) == "code":
            if re.search(r"httpRequest|fetch\s*\(|require\s*\(|axios", json.dumps(node["parameters"])):
                raise ValueError(f"Code node '{node['name']}' may call the internet. Stopped.")
        elif kind(node) == "wait":  # nobody wants to wait 30 days for a test
            node.update(type="n8n-nodes-base.noOp", typeVersion=1, parameters={})
        elif kind(node) not in LOCAL_NODES:
            if node.get("retryOnFail"):
                node.update(maxTries=2, waitBetweenTries=100)
            services.append(node["name"])
            node["parameters"] = fake_call(node, len(services) - 1, port, host)
            node.update(type="n8n-nodes-base.httpRequest", typeVersion=4.2)

    start = "Breaker start"
    safe["nodes"].append({
        "id": "breaker-start", "name": start, "type": "n8n-nodes-base.manualTrigger",
        "typeVersion": 1, "position": [-400, 0], "parameters": {},
    })
    safe["connections"][start] = {"main": [[{"node": triggers[0]["name"], "type": "main", "index": 0}]]}
    return {"id": "breakercopy00001", "name": "Breaker copy", "active": False,
            "nodes": safe["nodes"], "connections": safe["connections"],
            "settings": {"executionOrder": workflow.get("settings", {}).get("executionOrder", "v1")}}, services


def fake_call(node, number, port, host="127.0.0.1"):
    """Parameters for an HTTP node that sends what the real node would have sent.

    The original expressions are kept as they are, so n8n fills them in itself."""
    old = node["parameters"]
    new = {
        "method": "POST", "url": f"http://{host}:{port}/{number}",
        "sendBody": True, "contentType": "json", "options": {"timeout": PATIENCE * 1000},
    }
    if kind(node) == "httpRequest":
        fields = [{"name": "(address)", "value": old.get("url", "")}]
        fields += (old.get("queryParameters") or {}).get("parameters", [])
        fields += (old.get("bodyParameters") or {}).get("parameters", [])
        if old.get("jsonBody"):
            fields.append({"name": "(body)", "value": old["jsonBody"]})
    else:
        fields = [{"name": path, "value": value} for path, value in expressions(old)]
        if "autoMapInputData" in json.dumps(old):  # the node sends its whole input
            fields.append({"name": "(row)", "value": "={{ $json }}"})
        if kind(node) == "respondToWebhook":  # the real node hands its input on
            fields.append({"name": "(input)", "value": "={{ $json }}"})
    new["specifyBody"] = "keypair"
    new["bodyParameters"] = {"parameters": copy.deepcopy(fields)}
    return new


def expressions(value, path=""):
    """Every setting in a node that n8n fills in at run time, with its path."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from expressions(inner, f"{path}/{key}" if path else key)
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            yield from expressions(inner, f"{path}/{i}")
    elif isinstance(value, str) and value.startswith("="):
        yield path, value


class FakeServices:
    """A local web server that plays every outside service."""

    def __init__(self, replies, address="127.0.0.1"):
        self.replies, self.names = replies, []
        self.broken, self.how, self.calls = None, None, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("content-length", 0)))
                name = outer.names[int(self.path.strip("/"))]
                status, reply = outer.answer(name)
                sent = parse(raw)
                if isinstance(sent, dict) and "(input)" in sent:
                    reply = sent.pop("(input)")
                outer.calls.append({"service": name, "sent": sent})
                if name == outer.broken and outer.how == "timeout":
                    # The request arrived, and may well have worked. Only the answer is late.
                    time.sleep(PATIENCE + 1)
                    self.close_connection = True
                    return
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer((address, 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, name):
        good = self.replies.get(name, {"ok": True})
        if name != self.broken:
            return 200, good
        if self.how == "error_500":
            return 500, {"message": "fake server error"}
        if self.how == "rate_limit":
            return 429, {"message": "too many requests"}
        if self.how == "error_in_200":
            return 200, {"success": False, "error": "invalid request"}
        if self.how == "empty_reply":
            return 200, [] if isinstance(good, list) else {}
        return 200, {"data": {"result": "not what you expected"}}

    def reset(self, broken=None, how=None):
        self.broken, self.how, self.calls = broken, how, []


def parse(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return raw.decode(errors="replace")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# Trouble with n8n on this machine, not with the workflow under test.
TOOL_TROUBLE = re.compile(r"EADDRINUSE|task broker|Task request timed out|SQLITE_|could not be found", re.I)


SETTINGS = {
    "N8N_DIAGNOSTICS_ENABLED": "false", "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
    "N8N_TEMPLATES_ENABLED": "false", "N8N_LOG_LEVEL": "error",
    "GENERIC_TIMEZONE": "UTC", "TZ": "UTC",
}


class N8n:
    """Runs workflows in a throwaway n8n that knows nothing about the real one."""

    # Where the fake services listen, and the name n8n reaches them by.
    address = host = "127.0.0.1"

    def __init__(self, folder, command="n8n"):
        self.folder, self.command = folder, command
        self.env = {
            "PATH": os.environ["PATH"], "HOME": folder, "N8N_USER_FOLDER": folder,
            **SETTINGS,
            # n8n runs Code nodes through a helper on a fixed port. Pick a free one,
            # or two tests at the same time would break each other.
            "N8N_RUNNERS_BROKER_PORT": str(free_port()),
        }

    def cli(self, *args):
        return subprocess.run([self.command, *args], env=self.env, text=True,
                              capture_output=True, timeout=180)

    def save(self, text):
        path = os.path.join(self.folder, "copy.json")
        with open(path, "w") as f:
            f.write(text)
        return path

    def stop(self):
        pass

    def load(self, workflow):
        path = self.save(json.dumps([workflow]))
        done = self.cli("import:workflow", f"--input={path}")
        if done.returncode:
            raise RuntimeError("n8n would not import the copy:\n" + done.stdout + done.stderr)

    def run(self, workflow_id):
        """Return (finished without error, first line of the error)."""
        done = self.cli("execute", f"--id={workflow_id}", "--rawOutput")
        text = (done.stdout + done.stderr).strip()
        if done.returncode and (not text or TOOL_TROUBLE.search(text)):
            raise RuntimeError("n8n itself had trouble, so this result can't be trusted:\n" + text[:1500])
        return done.returncode == 0, text.split("\n")[0][:200]


def docker(*args, **more):
    return subprocess.run(["docker", *args], text=True, capture_output=True, timeout=180, **more)


def find_image():
    """The n8n image already on this machine: the running one first."""
    names = []
    for args in (("ps", "--format", "{{.Image}}"),
                 ("images", "--format", "{{.Repository}}:{{.Tag}}")):
        done = docker(*args)
        if done.returncode:
            raise RuntimeError("Docker is installed but not answering. Is it running?\n" + done.stderr.strip())
        names += done.stdout.split()
    for name in names:
        if re.search(r"(^|/)n8n(:|@|$)", name) and not name.endswith(":<none>"):
            return name
    raise RuntimeError("No n8n image found in Docker. Name yours with --docker IMAGE.")


class DockerN8n(N8n):
    """The same, in a new container made from the n8n image you already have.

    Your own n8n container is never entered, and none of its data is shared."""

    host = "host.docker.internal"
    home = "/tmp/tory"

    def __init__(self, image=None):
        self.image = image or find_image()
        self.name = f"tory-{uuid.uuid4().hex[:12]}"
        extra = []
        if sys.platform == "linux":  # Docker on Mac and Windows sets this up by itself
            extra = [f"--add-host={self.host}:host-gateway"]
            gateway = docker("network", "inspect", "bridge", "-f", "{{(index .IPAM.Config 0).Gateway}}")
            if can_listen_on(gateway.stdout.strip()):
                self.address = gateway.stdout.strip()
        settings = {**SETTINGS, "HOME": self.home, "N8N_USER_FOLDER": self.home,
                    "NO_PROXY": self.host, "no_proxy": self.host}
        for key, value in settings.items():
            extra += ["-e", f"{key}={value}"]
        # It removes itself after two hours, even if Tory is killed halfway.
        done = docker("run", "-d", "--rm", "--pull", "never", "--name", self.name, *extra,
                      "--entrypoint", "sh", self.image, "-c", f"mkdir -p {self.home} && exec sleep 7200")
        if done.returncode:
            raise RuntimeError(f"Docker could not start {self.image}:\n" + done.stderr.strip())

    def cli(self, *args):
        return docker("exec", self.name, "n8n", *args)

    def save(self, text):
        path = f"{self.home}/copy.json"
        done = docker("exec", "-i", self.name, "sh", "-c", f"cat > {path}", input=text)
        if done.returncode:
            raise RuntimeError("Could not copy the workflow into the container:\n" + done.stderr.strip())
        return path

    def stop(self):
        docker("rm", "-f", self.name)


def can_listen_on(address):
    try:
        with socket.socket() as s:
            s.bind((address, 0))
        return bool(address)
    except OSError:
        return False


def start_n8n(folder, image=None):
    """image: None picks for you, "" means Docker with the image it finds."""
    if image is None and shutil.which("n8n"):
        return N8n(folder)
    if shutil.which("docker"):
        return DockerN8n(image)
    raise RuntimeError("Neither n8n nor Docker was found on this machine.")


DATE = r"\d{4}-\d\d-\d\d"
CLOCK = re.compile(rf"{DATE}[T ]\d\d:\d\d(:\d\d)?(\.\d+)?(Z|[+-]\d\d:\d\d)?"
                   r"|\d{1,2}/\d{1,2}/\d{4}, \d{1,2}:\d\d:\d\d( [AP]M)?|\b20\d{10}\b")


def without_clock(calls):
    """Times change on every run. Replace them so only real differences are left,
    and sort, because the order of parallel branches means nothing."""
    text = CLOCK.sub("<time>", json.dumps(calls))
    return sorted(json.loads(text), key=lambda c: json.dumps(c, sort_keys=True))


def fill_dates(value):
    """'<today-3>' in a case file becomes the date three days ago."""
    def date(match):
        return str(datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=int(match[1] or 0)))
    return json.loads(re.sub(r"<today([+-]\d+)?>", date, json.dumps(value)))


def blank_on_a_good_day(safe, good_calls):
    """Fields a service should have been given, that were empty in the good run."""
    asked = {}
    for node in safe["nodes"]:
        fields = node["parameters"].get("bodyParameters", {}).get("parameters", [])
        asked[node["name"]] = [f["name"] for f in fields
                               if str(f["value"]).startswith("=") and not f["name"].startswith("(")]
    found = {}
    for call in good_calls:
        sent = call["sent"] if isinstance(call["sent"], dict) else {}
        empty = [f for f in asked.get(call["service"], []) if sent.get(f) in (None, "")]
        if empty:
            found[call["service"]] = empty
    return found


def judge(finished, calls, good_calls, broken, alarms=()):
    """Decide what a person running this workflow would have noticed.

    LOUD    n8n marked the run as failed.
    CAUGHT  the run finished and used an alarm: a node that tells a person.
    LOOK    it may be fine or wrong, so a person has to look: a new path with no
            alarm, or an empty list that stopped the work.
    SILENT  the run finished, but something was not sent, or was sent wrong.
    FINE    everything went out exactly as on a good day. For a service that refused
            or never answered, unnoticed() then has the last word.
    """
    if not finished:
        return "LOUD", "n8n stopped and marked the run as failed."

    def others(items):
        return [c for c in items if c["service"] != broken]

    usual = {c["service"] for c in good_calls}
    extra = [c["service"] for c in others(calls) if c["service"] not in usual]
    rung = [name for name in extra if name in alarms]
    if rung:
        return "CAUGHT", f"The workflow noticed and used '{rung[0]}'."
    if extra:
        return "LOOK", f"It went on to '{extra[0]}', which a good run never uses. Check that this is right."
    now, before = without_clock(others(calls)), without_clock(others(good_calls))
    if now == before:
        return "FINE", "Everything else went out as normal."
    for old in before:
        same = [c for c in now if c["service"] == old["service"]]
        if not same:
            return "SILENT", f"'{old['service']}' was never called. The run still shows as a success."
        if old not in same:
            return "SILENT", (f"'{old['service']}' was sent {json.dumps(same[0]['sent'])} "
                              f"instead of {json.dumps(old['sent'])}. The run still shows as a success.")
    return "SILENT", "The calls differ from a good day. The run still shows as a success."


def changed_fields(calls, good_calls, broken):
    """What the rest of the workflow sent differently, field by field.

    The report sentence holds whole JSON blobs, which nobody reads. This gives
    the page the few fields that actually changed."""
    def others(items):
        return [c for c in items if c["service"] != broken]
    now, before = without_clock(others(calls)), without_clock(others(good_calls))
    found = []
    for old in before:
        same = [c for c in now if c["service"] == old["service"]]
        if not same:
            found.append({"service": old["service"], "never_called": True})
            continue
        if old in same:
            continue
        sent, was = same[0]["sent"], old["sent"]
        if not isinstance(sent, dict) or not isinstance(was, dict):
            found.append({"service": old["service"], "field": "(the whole body)",
                          "got": short(sent), "expected": short(was)})
            continue
        for field in was:
            if sent.get(field) != was[field]:
                found.append({"service": old["service"], "field": field,
                              "got": short(sent.get(field)), "expected": short(was[field])})
    return found


def short(value, limit=58):
    """A value as a person would read it, cut if it runs long."""
    text = value if isinstance(value, str) else json.dumps(value)
    if text in ("null", "None") or text == "":
        return "(empty)"
    return text if len(text) <= limit else text[:limit - 1] + "\u2026"


def unnoticed(name, how):
    """Everything else went out as normal, but did the broken service do its own job?"""
    if how in ("error_500", "rate_limit"):
        return "SILENT", f"'{name}' refused, so its own work was not done. The run still shows as a success."
    if how == "error_in_200":
        return "LOOK", (f"'{name}' answered with an error inside a normal reply, and nothing checked it. "
                        "Matters if the real service reports errors this way.")
    if how == "timeout":
        return "LOOK", f"'{name}' never answered. Its work may or may not be done, and nobody was told."
    return "FINE", "Everything else went out as normal."


def company(node):
    """Who a node depends on: the web address for a web call, else the kind of node."""
    if kind(node) == "httpRequest":
        site = re.match(r"=?https?://([^/{}\s]+)", str(node["parameters"].get("url", "")))
        return site[1].lower() if site else node["name"]
    return kind(node)


def same_boat(workflow, name, calls, alarms):
    """The alarm that rang, if every one that rang depends on the service that broke."""
    nodes = {n["name"]: n for n in workflow["nodes"]}
    rang = [c["service"] for c in calls if c["service"] in alarms]
    if rang and all(company(nodes[a]) == company(nodes[name]) for a in rang):
        return rang[0]
    return None


def sent_twice(calls, good_calls, name):
    """True if the service was sent the same thing more often than on a good day."""
    def most(items):
        same = [json.dumps(c, sort_keys=True) for c in without_clock(items) if c["service"] == name]
        return max((same.count(s) for s in same), default=0)
    return most(calls) > most(good_calls)


def break_workflow(workflow, case, image=None):
    with tempfile.TemporaryDirectory() as folder:
        n8n = start_n8n(folder, image)
        try:
            return break_with(n8n, workflow, case)
        finally:
            n8n.stop()


def break_with(n8n, workflow, case):
    case = fill_dates(case)
    fake = FakeServices(case.get("replies", {}), n8n.address)
    safe, fake.names = make_safe_copy(workflow, case["trigger"], fake.port,
                                      case.get("trigger_name"), n8n.host)
    alarms = case.get("alarms", [])
    unknown = (set(case.get("replies", {})) | set(alarms)) - set(fake.names)
    if unknown:
        raise ValueError(f"The case file names nodes that are not services: {sorted(unknown)}")
    answers_only = {n["name"] for n in workflow["nodes"] if kind(n) == "respondToWebhook"}
    n8n.load(safe)
    fake.reset()
    finished, text = n8n.run(safe["id"])
    if not finished:
        raise RuntimeError("The good run already fails, so breaking it proves nothing:\n" + text)
    good_calls = fake.calls
    fake.reset()
    n8n.run(safe["id"])
    if without_clock(fake.calls) != without_clock(good_calls):
        raise RuntimeError("Two good runs gave different results, so a break could not be told apart.")
    results = []
    for name in dict.fromkeys(c["service"] for c in good_calls if c["service"] not in answers_only):
        for how in BREAKS:
            fake.reset(name, how)
            finished, text = n8n.run(safe["id"])
            if not any(c["service"] == name for c in fake.calls):
                raise RuntimeError(f"'{name}' was not called while testing it:\n{text}")
            verdict, why = judge(finished, fake.calls, good_calls, name, alarms)
            if (verdict == "SILENT" and how == "empty_reply"
                    and isinstance(fake.replies.get(name), list)):
                verdict, why = "LOOK", (f"Nothing came back from '{name}', so nothing was done. That is right on "
                                        "a quiet day and wrong in an outage. n8n shows a success for both.")
            if verdict == "FINE":
                verdict, why = unnoticed(name, how)
            alarm = same_boat(workflow, name, fake.calls, alarms) if verdict == "CAUGHT" else None
            if alarm and how in ("error_500", "rate_limit", "timeout"):
                verdict, why = "LOOK", (f"It used '{alarm}', but that goes through the same service as '{name}'. "
                                        "If the whole service is down, the warning won't arrive either.")
            if how == "timeout" and sent_twice(fake.calls, good_calls, name):
                why += (f" Also: '{name}' was asked again after the late answer. "
                        "Harmless if it only reads. If it writes, it may now be done twice.")
            row = {"service": name, "break": how, "verdict": verdict, "why": why}
            if verdict == "SILENT":
                row["changed"] = changed_fields(fake.calls, good_calls, name)
            results.append(row)
    fake.server.shutdown()
    reached = {c["service"] for c in good_calls}
    untested = [n for n in fake.names if n not in reached and n not in answers_only]
    return {"name": workflow.get("name", "This workflow"),
            "order": list(dict.fromkeys(c["service"] for c in good_calls)),
            "good_calls": good_calls, "already_blank": blank_on_a_good_day(safe, good_calls), "results": results, "untested": untested,
            "alert_set": bool(workflow.get("settings", {}).get("errorWorkflow"))}


def write_report(name, outcome):
    count = {v: sum(r["verdict"] == v for r in outcome["results"])
             for v in ("SILENT", "LOOK", "LOUD", "CAUGHT", "FINE")}
    lines = [f"# Break report: {name}", "",
             f"{len(outcome['results'])} breaks: {count['SILENT']} silent, {count['LOOK']} to look at, "
             f"{count['LOUD']} loud, {count['CAUGHT']} caught, {count['FINE']} fine.", ""]
    if count["LOUD"] and not outcome["alert_set"]:
        lines += ["No error workflow is set, so even the loud failures reach nobody "
                  "unless someone opens n8n.", ""]
    for service, fields in outcome["already_blank"].items():
        lines += [f"**Empty even on a good day:** {service} got nothing for "
                  + ", ".join(f"`{f}`" for f in fields) + ".", ""]
    lines += ["| Service | Its reply | Verdict | What happened |", "|---|---|---|---|"]
    for r in outcome["results"]:
        why = r["why"].replace("|", "\\|")
        lines.append(f"| {r['service']} | {r['break'].replace('_', ' ')} | {r['verdict']} | {why} |")
    if outcome["untested"]:
        lines += ["", "Not broken, because a good run never reaches them: "
                  + ", ".join(outcome["untested"]) + "."]
    lines += ["", "Run on a local copy with made up data and fake services. "
              "No credentials were used and nothing real was contacted. "
              "Fake services accept anything, so a real one may refuse a bad request "
              "and turn a SILENT into a LOUD."]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workflow")
    ap.add_argument("case", help="made up trigger data and good replies")
    ap.add_argument("--report")
    ap.add_argument("--html", help="write a one page visual report")
    ap.add_argument("--save", help="save this run, to compare with a later one")
    ap.add_argument("--before", help="a saved run to show beside this one")
    ap.add_argument("--docker", nargs="?", const="", metavar="IMAGE",
                    help="use the n8n image in Docker, even if n8n is installed too")
    args = ap.parse_args()
    with open(args.workflow) as f:
        workflow = json.load(f)
    with open(args.case) as f:
        case = json.load(f)
    try:
        outcome = break_workflow(workflow, case, args.docker)
    except (ValueError, RuntimeError) as error:
        sys.exit(f"Stopped: {error}")
    if args.save:
        with open(args.save, "w") as f:
            json.dump(outcome, f)
    if args.html:
        import page
        before = None
        if args.before:
            with open(args.before) as f:
                before = json.load(f)
        with open(args.html, "w") as f:
            f.write(page.build(outcome, before))
        print(f"Page written to {args.html}")
    report = write_report(workflow.get("name", args.workflow), outcome)
    print(report)
    if args.report:
        with open(args.report, "w") as f:
            f.write(report)
    sys.exit(1 if any(r["verdict"] == "SILENT" for r in outcome["results"]) else 0)


if __name__ == "__main__":
    main()
