---
name: break-replies
description: Break test an exported n8n workflow. Use when someone wants to know how their n8n workflow fails, whether it fails silently, or wants it made safer before it goes live.
---

# Break the replies

You test what an n8n workflow does when the services it depends on answer badly. Work only on an exported JSON file. Never connect to the person's live n8n, and never ask for credentials.

1. **Read the export.** Say in two sentences what the workflow does and which outside services it uses.
2. **Write the case file.** It holds made up trigger data and one good reply per service, using node names as keys. Look at which fields later nodes read, and include those. Never use real customer data. Show it to the person and ask if the replies look right.
   ```json
   {"trigger": {"body": {"order_id": "A17"}}, "replies": {"Get customer": {"name": "Asha Rao"}}, "alarms": ["Warn the team"]}
   ```
   `alarms` lists the nodes that tell a person something went wrong. With several triggers, add `"trigger_name"`. Write dates as `<today-3>`.
3. **Break it.** Run `python3 scripts/tory.py workflow.json case.json --report before.md --save before.json --html before.html` from this skill's folder. The page is the one to show the person; the markdown is for reading here. It uses `n8n` if installed, otherwise the n8n image already in Docker, in a new container that it removes afterwards. Expect about a minute for each two services. If it finds no image, run `docker images`, then add `--docker IMAGE`. Don't download an image without asking.
4. **Explain the SILENT rows first.** Say what a customer or teammate would have received, in plain words. LOUD means n8n marked the run as failed. CAUGHT means an alarm node was used. LOOK means the person must decide if it is right. Start with anything listed as "Empty even on a good day": that is broken already.
5. **Fix a copy.** Ask before changing anything. Make the smallest change that turns SILENT into CAUGHT or LOUD: check the reply before using it, use the error output, add a message to a person, set an error workflow. Send that message through a different service from the one it warns about, or a full outage silences both. Save as a new file and keep the original.
6. **Break the fixed copy** with the same case file: `python3 scripts/tory.py fixed.json case.json --report after.md --html after.html --before before.json`. The page then shows what went unnoticed before and after, side by side. Never say it is fixed without this second run.

If the script stops with a message, tell the person what it said. Don't work around it: it refuses workflows it can't test safely.

Never claim more than the test shows. It covers six bad replies per service, on made up data. Fake services accept anything, so a real one may refuse a bad request and turn a SILENT into a LOUD.
