"""Check each configured provider: connectivity and tool-calling support.
Run:  python -m app.llm_check
"""
import time

from app.llm import build_client, configured_providers, model_name
from app.tools import READ_ONLY_TOOLS


def main() -> None:
    names = configured_providers()
    if not names:
        print("No provider keys found in .env")
        return
    print(f"{'provider':<12}{'model':<28}{'ping':<8}{'tool call':<11}{'latency'}")
    for name in names:
        model = model_name(name)
        ping = tool = "FAIL"
        start = time.time()
        try:
            build_client(name).invoke("Reply with the single word OK.")
            ping = "ok"
            resp = build_client(name, READ_ONLY_TOOLS).invoke(
                "Which inventory items are below their reorder level? Use your tools."
            )
            tool = "ok" if resp.tool_calls else "NO TOOL"
        except Exception as exc:  # noqa: BLE001
            print(f"  {name} error: {type(exc).__name__}: {str(exc)[:160]}")
        print(f"{name:<12}{model:<28}{ping:<8}{tool:<11}{time.time() - start:.1f}s")


if __name__ == "__main__":
    main()
