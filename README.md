<p align="center"><img src="assets/tory.png" width="420" alt="Tory, an octopus pulling a plug out of its socket"></p>

# Tory for n8n

**Your n8n workflow says "success". Did it actually work?**

Tory runs a safe copy of your workflow on your own computer, makes every service it depends on answer badly, and shows you which failures nobody would notice. It works inside Claude Code, which then fixes a copy, and Tory breaks it again to prove the fix.

Here is one it catches. A workflow looks up a customer, then tells the team on Slack. One day the lookup comes back empty. n8n shows a green success, and the team gets:

> New order from , email

Nobody is told, and every order after that looks the same.

| Sample workflow | Breaks | Silent before | Silent after the fix |
|---|---|---|---|
| Order alert, made up data | 12 | 3 | 0 |

## Try it
In the folder above `tory`:

```
claude --plugin-dir ./tory
```

Then ask: *Break test the sample workflow in tory/examples/order_alert.json*. For your own, export the workflow from n8n as a file and point to that instead.

Without Claude Code:

```
python3 tory/skills/break-replies/scripts/tory.py tory/examples/order_alert.json tory/examples/order_case.json
```

## What it tells you
| Verdict | Meaning |
|---|---|
| SILENT | It looked fine and wasn't |
| LOUD | n8n marked the run as failed |
| CAUGHT | The workflow warned a person |
| LOOK | It may be fine or wrong, you decide. Also used when the warning goes through the service that broke |
| FINE | Everything else went out as normal |

## The report
Tory writes a markdown report to read in the terminal. Add `--html report.html` and it also draws
the run as one page you can show someone: it leads with how many breaks went unnoticed, says in
plain words what each service did, and keeps the raw calls folded away at the bottom.

Add `--save before.json` on the first run and `--before before.json` on the run after the fix, and
the page puts the two side by side. Examples: [before](results/pages/order-alert-before.html),
[after](results/pages/order-alert-after.html).

## What you need
Python 3.9 or newer, and n8n either installed or in Docker. No Python packages. Tested with n8n 2.50.20.

**n8n in Docker:** nothing to set up. If `n8n` isn't installed, Tory starts a new container from the n8n image you already have, runs the test there and removes it. Your own n8n container is never entered and none of its data is shared. If your image has another name, add `--docker your-image`. The sample has been run on a Mac with n8n in Docker. The full set was run on Linux.

## Safety
Credentials are removed. Every node that isn't on a short list of local ones is replaced by a call to a fake service on your own machine. Code nodes that may use the internet are refused.

## What it can't do yet
* Tests one trigger at a time. No AI nodes, no sub workflows. Waits are skipped.
* Six bad replies: error 500, too many requests, no answer in time, an empty reply, the wrong shape, and an error inside a normal reply. The last one is a general form, real services word it their own way.
* After a late answer it can see that a step ran again. It can't know whether the real service had already done the work.
* Slack, Sheets and similar nodes are played by a plain web call, so their own quirks aren't tested.
* Fake services accept anything. A real one may refuse a bad request, which turns a SILENT into a LOUD.
* Keys typed straight into a node, instead of saved as credentials, stay in the local test copy. It is deleted after the run.

## Tried on real templates
Nine public templates, 276 breaks: 38 silent, 48 to look at, 105 loud, 9 caught. Details, credits and limits in [results](results/README.md).

## Related work
[Break My Workflow](https://github.com/Smekkamite/break-my-workflow) breaks what goes **into** a workflow. This one breaks what services **answer**.

## Tests
`python3 -m unittest discover tests`. The last one needs `n8n` installed, the others do not.

## Who made this
[Raghul Ganesh Babu](https://ciresiktha.com). The idea and direction are mine, the code was written with Claude. Tory is the younger sibling of [Mimo](https://mimo.ciresiktha.com). The name has nothing to do with politics.


The look, in one page: [assets/BRAND.md](assets/BRAND.md).

Free to use and change under the [MIT licence](LICENSE).

Found something it gets wrong? Open an issue with a workflow that shows it. Take out your keys and customer data first.
