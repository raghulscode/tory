# Nine public n8n templates, broken a second way

Run on 28 Dec 2026 with n8n 2.50.20. Local copies, made up data, fake services. `10705b` is the second trigger of template 10705, so there are ten runs.

| Template | Author | Breaks | Silent | Look | Loud | Caught |
|---|---|---|---|---|---|---|
| [10705](https://n8n.io/workflows/10705) (both triggers) | Deniz | 30 | 2 | 5 | 15 | 0 |
| [17473](https://n8n.io/workflows/17473) | Chijioke Ogbonna | 42 | 3 | 9 | 12 | 6 |
| [6687](https://n8n.io/workflows/6687) | Candra Reza | 18 | 0 | 3 | 9 | 0 |
| [11253](https://n8n.io/workflows/11253) | Omer Fayyaz | 30 | 22 | 4 | 0 | 0 |
| [10147](https://n8n.io/workflows/10147) | Rahul Joshi | 24 | 2 | 4 | 12 | 0 |
| [17576](https://n8n.io/workflows/17576) | iamvaar | 42 | 3 | 6 | 21 | 0 |
| [22161](https://n8n.io/workflows/22161) | Aris Automations | 18 | 4 | 5 | 0 | 3 |
| [16975](https://n8n.io/workflows/16975) | 43 Sunsets | 18 | 2 | 3 | 9 | 0 |
| [5676](https://n8n.io/workflows/5676) | David Olusola | 54 | 0 | 9 | 27 | 0 |
| **Total** | | **276** | **38** | **48** | **105** | **9** |

The other 76 changed nothing.

This replaces a first run with three kinds of break (138 breaks, 16 silent). That version missed failures where a service refused its own work and n8n still showed a success. Fixed in 0.4.0. Since 0.5.0, a warning that goes through the service that broke no longer counts as caught.

## Worth knowing
* **11253:** when Calendly fails, the workflow carries on and answers `"success": true` with the booking link `?name=Asha%20Rao&email=...`. There is no web address in it.
* **6687:** the Salesforce lead is sent with no name, email or phone on a good day. The template reads `$nodes["..."]`. In a separate check on n8n 2.50.20, `$node["..."]` worked and `$nodes["..."]` gave nothing. A real Salesforce would probably refuse it.
* **17473:** if posting to Slack fails, it sends an error alert, through Slack. If Slack is down, both are lost.
* **22161:** when saving fails, it tells the caller the truth and emails a person, which is better than most. But if the urgent call-back email itself is refused, n8n still shows a success and nobody is told.

## Read this before quoting the numbers
* Fake services accept anything. A real one may refuse a bad request, which turns a SILENT into a LOUD. 11253 stays silent either way, because it is set to carry on after errors.
* Template 5676 checks the email in the wrong place, so a normal web request never gets past its first step. The test data was shaped to get past it.
* In 10705 the reminder part needs `Called` to be a real true or false. The test data gives it that.
* These are free starting points, shared by people who didn't have to. This is not a ranking.
* The templates themselves are not included. Get them from the links.
