"""Draws the one page report that Tory writes after a break run.

The markdown report is for reading in a terminal. This is for showing someone:
it leads with the number of failures nobody would have noticed, then says in
plain words what each one did, and keeps the raw calls out of the way.

Colours and marks follow assets/BRAND.md. Peach means SILENT and nothing else,
and every verdict has a shape as well as a colour, so the page still reads in
grey and for anyone colour blind.
"""
import datetime
import html
import json

NAVY, PAPER, PEACH = "#14213D", "#FBF9F4", "#F5B69E"
ORDER = ["SILENT", "LOOK", "LOUD", "CAUGHT", "FINE"]
SAYS = {"SILENT": "Nobody would have noticed", "LOOK": "A person has to decide",
        "LOUD": "n8n marked the run failed", "CAUGHT": "An alarm went off",
        "FINE": "Went out as normal"}
MARK = {
    "SILENT": f'<circle cx="26" cy="26" r="15" fill="{PEACH}"/>',
    "LOOK": f'<circle cx="26" cy="26" r="13" fill="none" stroke="{NAVY}" stroke-width="5"/>',
    "LOUD": f'<rect x="21" y="9" width="10" height="22" rx="5" fill="{NAVY}"/>'
            f'<circle cx="26" cy="40" r="5.5" fill="{NAVY}"/>',
    "CAUGHT": f'<path d="M14,27 L23,36 L40,16" fill="none" stroke="{NAVY}" stroke-width="6" '
              'stroke-linecap="round" stroke-linejoin="round"/>',
    "FINE": f'<rect x="12" y="23" width="28" height="6" rx="3" fill="{NAVY}"/>',
}
TORY = f'''<svg viewBox="0 0 1000 1000" class="tory" role="img" aria-label="Tory">
<defs><filter id="ink" filterUnits="userSpaceOnUse" x="-20" y="-20" width="1040" height="1040">
<feTurbulence type="fractalNoise" baseFrequency=".035" numOctaves="3" seed="4" result="n"/>
<feDisplacementMap in="SourceGraphic" in2="n" scale="9" result="d"/>
<feTurbulence type="fractalNoise" baseFrequency=".22 .7" numOctaves="2" seed="9" result="g"/>
<feColorMatrix in="g" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -11 8.1" result="m"/>
<feComposite in="d" in2="m" operator="in"/></filter></defs>
<g filter="url(#ink)" transform="translate(0 150)">
<path d="M262,500 C228,330 300,150 500,146 C704,142 782,330 742,500 C740,560 700,600 640,600
 L360,600 C300,600 264,560 262,500Z" fill="{NAVY}"/>
<g fill="{PAPER}"><ellipse cx="372" cy="238" rx="30" ry="15" transform="rotate(-42 372 238)"/>
<ellipse cx="418" cy="200" rx="13" ry="9" transform="rotate(-30 418 200)"/></g>
<ellipse cx="408" cy="396" rx="72" ry="76" fill="{PAPER}"/><circle cx="424" cy="408" r="36" fill="{NAVY}"/>
<circle cx="437" cy="394" r="11" fill="{PAPER}"/>
<path d="M532,392 L676,356 C684,430 646,464 604,462 C562,460 536,430 532,392Z" fill="{PAPER}"/>
<circle cx="592" cy="412" r="30" fill="{NAVY}"/><circle cx="603" cy="401" r="9" fill="{PAPER}"/>
<path d="M324,300 C356,276 420,268 462,290" fill="none" stroke="{PAPER}" stroke-width="13" stroke-linecap="round"/>
<path d="M526,352 L686,312" fill="none" stroke="{PAPER}" stroke-width="15" stroke-linecap="round"/>
<g fill="{NAVY}"><path d="M486,104 L500,22 L516,104Z"/><path d="M402,116 L372,46 L430,104Z"/>
<path d="M598,116 L630,46 L572,104Z"/></g>
<path d="M300,575 C300,660 240,700 196,676" fill="none" stroke="{NAVY}" stroke-width="54" stroke-linecap="round"/>
<path d="M420,590 C420,700 376,742 330,736" fill="none" stroke="{NAVY}" stroke-width="54" stroke-linecap="round"/>
<path d="M580,590 C580,700 624,742 670,736" fill="none" stroke="{NAVY}" stroke-width="54" stroke-linecap="round"/>
<path d="M700,575 C700,660 760,700 804,676" fill="none" stroke="{NAVY}" stroke-width="54" stroke-linecap="round"/>
</g></svg>'''

CSS = f'''
@import url('https://fonts.googleapis.com/css2?family=Forum&family=Montserrat:wght@400;500;600&display=swap');
*{{box-sizing:border-box;margin:0}}
body{{background:{PAPER};color:{NAVY};font-family:Montserrat,"Helvetica Neue",Arial,sans-serif;
 font-weight:500;font-size:15px;line-height:1.6;padding:28px}}
.page{{max-width:800px;margin:0 auto}}
.forum{{font-family:Forum,Georgia,"Times New Roman",serif;font-weight:400}}
.eyebrow{{font-size:11px;font-weight:600;letter-spacing:.2em;text-transform:uppercase;opacity:.65}}
.meta{{font-size:12px;font-weight:600;opacity:.6}}
h1{{font-size:46px;line-height:1.08;font-weight:400;margin-top:6px}}
h2{{font-size:26px;font-weight:400;margin-bottom:22px}}
header{{display:flex;gap:24px;align-items:flex-start}}
.tory{{width:88px;height:88px;flex:none;margin-top:-8px}}
.line{{font-size:30px;line-height:1.3;margin:36px 0 0}}
mark{{background:{PEACH};color:{NAVY}}}
hr{{border:0;border-top:1px dashed rgba(20,33,61,.4);margin:36px 0}}
.counts{{display:grid;grid-template-columns:repeat(5,1fr);gap:28px 20px}}
@media (max-width:640px){{.counts{{grid-template-columns:repeat(2,1fr)}}}}
.counts svg{{width:30px;height:30px;display:block;margin-bottom:10px}}
.n{{font-size:40px;line-height:1}}
.counts .eyebrow{{margin-top:4px}}
.note{{display:flex;gap:12px;margin-top:28px;align-items:baseline}}
.note svg{{width:15px;height:15px;flex:none;transform:translateY(2px)}}
.ba{{display:flex;gap:72px}}
.ba .n{{font-size:60px}}
.step{{border-top:1px dashed rgba(20,33,61,.4);padding:26px 0;display:flex;gap:20px}}
.step svg{{width:34px;height:34px;flex:none}}
.who{{font-size:24px;line-height:1.1}}
.said{{margin-top:18px}}
.said:first-of-type{{margin-top:14px}}
.said svg{{width:15px;height:15px;transform:translateY(2px);margin-right:8px}}
.fields{{margin-top:8px;font-size:12px;font-weight:500;line-height:1.9}}
.fields b{{font-weight:600}}
.quiet{{opacity:.6}}
table{{border-collapse:collapse;width:100%;font-size:12px;margin-top:20px}}
th,td{{text-align:left;padding:8px 14px 8px 0;vertical-align:top;
 border-bottom:1px dashed rgba(20,33,61,.4)}}
th{{font-weight:600;letter-spacing:.2em;text-transform:uppercase;font-size:11px;opacity:.65}}
details{{margin-top:36px}}
summary{{cursor:pointer;list-style:none;font-size:11px;font-weight:600;letter-spacing:.2em;
 text-transform:uppercase;opacity:.65}}
summary::-webkit-details-marker{{display:none}}
footer{{margin-top:40px;font-size:12px;font-weight:500;opacity:.6;line-height:1.75}}
@media print{{body{{padding:0}} details{{display:none}}}}
'''


def e(text):
    return html.escape(str(text))


def tally(results):
    return {v: sum(r["verdict"] == v for r in results) for v in ORDER}


def worst(rows):
    for v in ORDER:
        if any(r["verdict"] == v for r in rows):
            return v
    return "FINE"


def groups(rows):
    """One entry per thing that actually happened, however many breaks caused it."""
    out = []
    for row in rows:
        for seen in out:
            if seen["verdict"] == row["verdict"] and seen["why"] == row["why"]:
                seen["breaks"].append(row["break"])
                break
        else:
            out.append({"verdict": row["verdict"], "why": row["why"],
                        "changed": row.get("changed") or [], "breaks": [row["break"]]})
    return sorted(out, key=lambda g: (ORDER.index(g["verdict"]), -len(g["breaks"])))


def plainly(why, changed):
    """The sentence to show above the field list, without the raw calls in it."""
    if not changed:
        return why
    first = changed[0]
    if first.get("never_called"):
        return (f"'{first['service']}' was never called. "
                "The run still shows as a success.")
    who = {c["service"] for c in changed}
    name = f"'{first['service']}'" if len(who) == 1 else "the services after it"
    if len(who) == 1:
        return f"{name} was sent the wrong thing. The run still shows as a success."
    return "The services after it were sent the wrong thing. The run still shows as a success."


PLAIN = {"(body)": "the body", "(row)": "the row", "(address)": "the address",
         "(input)": "the input", "(the whole body)": "the body"}


def cut(text, limit=58):
    """Values are cut again here, so an older saved run still reads on the page."""
    text = str(text)
    return text if len(text) <= limit else text[:limit - 1] + "\u2026"


def fields(changed):
    """The few settings that came out different, with the wrong value marked."""
    if not changed:
        return ""
    lines = ""
    for c in changed[:5]:
        if c.get("never_called"):
            lines += f'<div><b>{e(c["service"])}</b> was never called</div>'
        else:
            lines += (f'<div><b>{e(c["service"])}</b>, {e(c["field"])}: '
                      f'<mark>{e(cut(c["got"]))}</mark> '
                      f'<span class="quiet">instead of {e(cut(c["expected"]))}</span></div>')
    rest = len(changed) - 5
    if rest > 0:
        lines += f'<div class="quiet">and {rest} more</div>'
    return f'<div class="fields">{lines}</div>'


def build(outcome, before=None):
    results = outcome["results"]
    count, total = tally(results), len(results)
    silent = count["SILENT"]
    name = outcome.get("name", "This workflow")

    line = (f'{silent} of {total} breaks <mark>went unnoticed</mark>.' if silent
            else f'None of the {total} breaks went unnoticed.')

    counts = "".join(
        f'<div><svg viewBox="0 0 52 52">{MARK[v]}</svg>'
        f'<div class="n forum">{count[v]}</div>'
        f'<div class="eyebrow">{e(SAYS[v])}</div></div>' for v in ORDER)

    notes = ""
    for service, blank in outcome.get("already_blank", {}).items():
        notes += (f'<div class="note"><svg viewBox="0 0 52 52">{MARK["SILENT"]}</svg>'
                  f'<div>On a good day {e(service)} is already given nothing for '
                  f'{e(", ".join(blank))}.</div></div>')
    if count["LOUD"] and not outcome.get("alert_set"):
        notes += ('<div class="note"><svg viewBox="0 0 52 52">' + MARK["LOUD"] +
                  '</svg><div>No error workflow is set, so the loud failures reach nobody '
                  'either, unless someone opens n8n.</div></div>')

    steps = ""
    for service in outcome.get("order") or sorted({r["service"] for r in results}):
        rows = [r for r in results if r["service"] == service]
        if not rows:
            continue
        said = ""
        for g in groups(rows):
            said += (f'<div class="said"><svg viewBox="0 0 52 52">{MARK[g["verdict"]]}</svg>'
                     f'{e(plainly(g["why"], g["changed"]))}{fields(g["changed"])}'
                     f'<div class="meta" style="margin-top:6px">When it '
                     f'{e(", ".join(b.replace("_", " ") for b in g["breaks"]))}</div></div>')
        steps += (f'<div class="step"><svg viewBox="0 0 52 52">{MARK[worst(rows)]}</svg><div>'
                  f'<div class="who forum">{e(service)}</div>'
                  f'<div class="meta">{sum(r["verdict"] == "SILENT" for r in rows)} of '
                  f'{len(rows)} went unnoticed</div>{said}</div></div>')

    compare = ""
    if before:
        was = tally(before["results"])["SILENT"]
        compare = (f'<hr><h2 class="forum">Before and after the fix</h2><div class="ba">'
                   f'<div><div class="n forum">{was}</div>'
                   f'<div class="eyebrow">Unnoticed before</div></div>'
                   f'<div><div class="n forum">{silent}</div>'
                   f'<div class="eyebrow">Unnoticed after</div></div></div>')

    table = "".join(
        f'<tr><td>{e(r["service"])}</td><td>{e(r["break"].replace("_", " "))}</td>'
        f'<td>{e(r["verdict"])}</td><td>{e(r["why"])}</td></tr>' for r in results)
    untested = ""
    if outcome.get("untested"):
        untested = (f'<div class="note" style="margin-top:26px"><div class="quiet">Never reached '
                    f'on a good day, so never broken: {e(", ".join(outcome["untested"]))}.</div></div>')

    day = datetime.datetime.now().strftime("%d %B %Y")
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Break report: {e(name)}</title><style>{CSS}</style></head>
<body><div class="page">
<header>{TORY}<div><div class="eyebrow">Tory for n8n &middot; {day}</div>
<h1 class="forum">{e(name)}</h1></div></header>
<div class="line forum">{line}</div>
{compare}
<hr><div class="counts">{counts}</div>{notes}
<hr><h2 class="forum">Service by service</h2>
{steps}{untested}
<details><summary>Every break, one by one</summary>
<table><tr><th>Service</th><th>Its reply</th><th>Verdict</th><th>What happened</th></tr>
{table}</table></details>
<footer>Local copy, made up data, every service replaced by a fake one that answers badly.
Six bad replies each. A real service may refuse a bad request where a fake one accepts it, which
turns some of these from silent into loud.</footer>
</div></body></html>'''
