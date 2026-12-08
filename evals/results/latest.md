| Provider | Model | Passed | Failed | Errors | Avg time (s) | Avg model calls |
|---|---|---|---|---|---|---|
| gemini | gemini-2.5-flash | 19/19 | 0 | 0 | 10.6 | 2.6 |
| groq | openai/gpt-oss-120b | 18/19 | 1 | 0 | 2.5 | 2.7 |

**By difficulty (passed / scored)**

| Difficulty | gemini | groq |
|---|---|---|
| easy | 4/4 | 4/4 |
| medium | 4/4 | 3/4 |
| hard | 11/11 | 11/11 |

**Failures and errors**

- `groq` / `draft-valid-po` (fail): called draft_purchase_order; answer mentions 22680 / 22,680; 1 PO(s) in database; PO 1 is draft
