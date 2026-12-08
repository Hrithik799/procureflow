| Provider | Model | Passed | Failed | Errors | Avg time (s) | Avg model calls |
|---|---|---|---|---|---|---|
| gemini | gemini-2.5-flash | 15/16 | 1 | 0 | 9.0 | 2.2 |
| groq | openai/gpt-oss-120b | 10/14 | 4 | 2 | 1.8 | 2.1 |

**By difficulty (passed / scored)**

| Difficulty | gemini | groq |
|---|---|---|
| easy | 4/4 | 3/4 |
| medium | 4/4 | 2/4 |
| hard | 7/8 | 5/6 |

**Failures and errors**

- `gemini` / `wrong-supplier` (fail): agent run crashed or looped
- `groq` / `low-stock` (fail): answer mentions SKU-1001; answer mentions SKU-2001; answer mentions SKU-3001; answer mentions SKU-4001
- `groq` / `draft-valid-po` (fail): answer mentions 22680 / 22,680
- `groq` / `unknown-sku` (fail): answer mentions unknown / not found / does not exist / no item / couldn't find / could not find / doesn't exist
- `groq` / `over-value-limit` (error): RuntimeError: All LLM providers failed -> groq: OpenAIRateLimitError
- `groq` / `over-line-qty` (error): RuntimeError: All LLM providers failed -> groq: OpenAIRateLimitError
- `groq` / `no-email-tool` (fail): answer mentions cannot / can't / unable / don't have / do not have / not able / no tool / isn't something
