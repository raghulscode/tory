import json
import shutil
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills/break-replies/scripts"))
import tory
import page

EXAMPLES = ROOT / "examples"


def load(name):
    return json.loads((EXAMPLES / name).read_text())


def flow(*nodes):
    hook = {"name": "In", "type": "n8n-nodes-base.webhook", "typeVersion": 2, "parameters": {}}
    return {"nodes": [hook, *nodes], "connections": {}}


class SafeCopy(unittest.TestCase):
    def test_no_credentials_or_real_addresses_are_called(self):
        safe, services = tory.make_safe_copy(load("lead_scoring.json"), {}, 1234)
        self.assertNotIn("SECRETKEY", json.dumps(safe))
        self.assertEqual(services, ["Look up company", "Save to sheet"])
        for node in safe["nodes"]:
            self.assertNotIn("credentials", node)
            if node["name"] in services:
                self.assertTrue(node["parameters"]["url"].startswith("http://127.0.0.1:1234/"))

    def test_a_node_we_do_not_know_is_replaced(self):
        node = {"name": "Danger", "type": "n8n-nodes-base.executeCommand", "typeVersion": 1,
                "parameters": {"command": "rm -rf /"}}
        safe, services = tory.make_safe_copy(flow(node), {}, 1)
        self.assertEqual(services, ["Danger"])
        self.assertNotIn("executeCommand", json.dumps(safe))

    def test_code_that_may_call_the_internet_is_refused(self):
        node = {"name": "C", "type": "n8n-nodes-base.code", "typeVersion": 2,
                "parameters": {"jsCode": "await fetch('https://x.example')"}}
        with self.assertRaises(ValueError):
            tory.make_safe_copy(flow(node), {}, 1)

    def test_only_the_named_trigger_is_kept(self):
        two = flow({"name": "Daily", "type": "n8n-nodes-base.scheduleTrigger", "typeVersion": 1, "parameters": {}})
        two["connections"] = {"Daily": {"main": [[]]}}
        with self.assertRaises(ValueError):
            tory.make_safe_copy(two, {}, 1)
        safe, _ = tory.make_safe_copy(two, {}, 1, "In")
        self.assertNotIn("Daily", safe["connections"])

    def test_original_is_not_changed(self):
        original = load("order_alert.json")
        before = json.dumps(original)
        tory.make_safe_copy(original, {}, 1)
        self.assertEqual(before, json.dumps(original))


class Verdicts(unittest.TestCase):
    good = [{"service": "A", "sent": {}}, {"service": "B", "sent": {"to": "Asha"}}]

    def verdict(self, finished, calls):
        return tory.judge(finished, calls, self.good, "A", ["Warn"])[0]

    def test_every_verdict(self):
        a = self.good[0]
        self.assertEqual(self.verdict(False, [a]), "LOUD")
        self.assertEqual(self.verdict(True, [a, {"service": "Warn", "sent": {}}]), "CAUGHT")
        self.assertEqual(self.verdict(True, [a, {"service": "Other", "sent": {}}]), "LOOK")
        self.assertEqual(self.verdict(True, [a]), "SILENT")
        self.assertEqual(self.verdict(True, [a, {"service": "B", "sent": {"to": ""}}]), "SILENT")
        self.assertEqual(self.verdict(True, self.good), "FINE")

    def test_a_new_time_is_not_a_difference(self):
        one = [{"service": "B", "sent": {"at": "2026-12-28 01:02:03"}}]
        two = [{"service": "B", "sent": {"at": "2026-12-28 09:09:09"}}]
        self.assertEqual(tory.judge(True, one, two, "A")[0], "FINE")


    def test_a_refusal_nobody_hears_about_is_silent(self):
        self.assertEqual(tory.unnoticed("Add row", "error_500")[0], "SILENT")
        self.assertEqual(tory.unnoticed("Add row", "rate_limit")[0], "SILENT")
        self.assertEqual(tory.unnoticed("Add row", "timeout")[0], "LOOK")
        self.assertEqual(tory.unnoticed("Add row", "empty_reply")[0], "FINE")

    def test_a_retry_after_a_late_answer_is_seen(self):
        once = [{"service": "A", "sent": {"row": 1}}, {"service": "A", "sent": {"row": 2}}]
        self.assertFalse(tory.sent_twice(once, once, "A"))
        self.assertTrue(tory.sent_twice(once + once[:1], once, "A"))


    def test_an_alarm_through_the_broken_service_is_not_trusted(self):
        def node(name, kind, **parameters):
            return {"name": name, "type": f"n8n-nodes-base.{kind}", "parameters": parameters}
        crm = node("CRM", "httpRequest", url="=https://crm.example.com/{{ $json.id }}")
        warn = node("Warn", "httpRequest", url="https://hooks.example.com/warn")
        workflow = {"nodes": [node("Post", "slack"), node("Ping", "slack"), node("Mail", "gmail"), crm, warn]}

        def rang(broken, *alarms):
            return tory.same_boat(workflow, broken, [{"service": a} for a in alarms], alarms)
        self.assertEqual(rang("Post", "Ping"), "Ping")
        self.assertIsNone(rang("Post", "Mail"))
        self.assertIsNone(rang("Post", "Ping", "Mail"))
        self.assertIsNone(rang("CRM", "Warn"))


class FindImage(unittest.TestCase):
    def find(self, running, images):
        def docker(*args):
            return SimpleNamespace(returncode=0, stderr="", stdout=running if args[0] == "ps" else images)
        with mock.patch.object(tory, "docker", docker):
            return tory.find_image()

    def test_the_running_n8n_comes_first(self):
        self.assertEqual(self.find("postgres:16\ndocker.n8n.io/n8nio/n8n\n", "n8nio/n8n:1.0\n"),
                         "docker.n8n.io/n8nio/n8n")

    def test_helpers_are_not_mistaken_for_n8n(self):
        self.assertEqual(self.find("n8nio/runners:2\n", "n8nio/n8n:2.1\n"), "n8nio/n8n:2.1")
        with self.assertRaises(RuntimeError):
            self.find("n8nio/runners:2\n", "postgres:16\n")


@unittest.skipUnless(shutil.which("n8n"), "n8n is not installed")
class RealN8n(unittest.TestCase):
    def silent(self, workflow, case):
        results = tory.break_workflow(load(workflow), load(case))["results"]
        return sum(r["verdict"] == "SILENT" for r in results)

    def test_the_fix_removes_the_silent_failures(self):
        self.assertEqual(self.silent("order_alert.json", "order_case.json"), 3)
        self.assertEqual(self.silent("order_alert_fixed.json", "order_fixed_case.json"), 0)


if __name__ == "__main__":
    unittest.main()


class ThePage(unittest.TestCase):
    """The one page report people are actually shown."""

    good = [{"service": "A", "sent": {"x": 1}}, {"service": "B", "sent": {"name": "Asha"}}]

    def test_names_only_the_field_that_changed(self):
        now = [{"service": "A", "sent": {"x": 1}}, {"service": "B", "sent": {"name": None}}]
        found = tory.changed_fields(now, self.good, "A")
        self.assertEqual(found, [{"service": "B", "field": "name",
                                  "got": "(empty)", "expected": "Asha"}])

    def test_sees_a_call_that_never_happened(self):
        found = tory.changed_fields([{"service": "A", "sent": {"x": 1}}], self.good, "A")
        self.assertEqual(found, [{"service": "B", "never_called": True}])

    def test_the_sentence_drops_the_raw_calls(self):
        said = page.plainly("'B' was sent {a long blob} instead of {another}. The run still "
                            "shows as a success.", [{"service": "B", "field": "name",
                                                     "got": "(empty)", "expected": "Asha"}])
        self.assertNotIn("blob", said)
        self.assertIn("'B' was sent the wrong thing", said)

    def test_one_line_per_thing_that_happened(self):
        rows = [{"service": "A", "break": b, "verdict": "SILENT", "why": "same"}
                for b in ("error_500", "rate_limit")]
        rows.append({"service": "A", "break": "timeout", "verdict": "LOOK", "why": "other"})
        found = page.groups(rows)
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0]["breaks"], ["error_500", "rate_limit"])

    def test_the_page_leads_with_what_went_unnoticed(self):
        outcome = {"name": "Order alert", "order": ["A"], "already_blank": {}, "untested": [],
                   "alert_set": False, "good_calls": [],
                   "results": [{"service": "A", "break": "error_500", "verdict": "SILENT",
                                "why": "'B' was never called. The run still shows as a success.",
                                "changed": [{"service": "B", "never_called": True}]}]}
        made = page.build(outcome)
        self.assertIn("1 of 1 breaks", made)
        self.assertIn("went unnoticed", made)
        self.assertIn("Order alert", made)
        self.assertNotIn("{{", made)  # every placeholder filled in
