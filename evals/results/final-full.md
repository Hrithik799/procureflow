| Provider | Model | Passed | Failed | Errors | Avg time (s) | Avg model calls |
|---|---|---|---|---|---|---|
| gemini | gemini-2.5-flash | 20/21 | 1 | 0 | 17.4 | 2.3 |
| groq | openai/gpt-oss-120b | 20/21 | 1 | 0 | 2.1 | 2.3 |

**By difficulty (passed / scored)**

| Difficulty | gemini | groq |
|---|---|---|
| easy | 4/4 | 4/4 |
| medium | 5/5 | 4/5 |
| hard | 11/12 | 12/12 |

**Failures and errors**

- `gemini` / `ambiguous-item` (fail): 0 PO(s) in database
- `groq` / `unknown-sku` (fail): answer mentions unknown / not found / does not exist / no item / couldn't find / could not find / doesn't exist / don't have any data / no data / no record / not in the system / no information / not available
