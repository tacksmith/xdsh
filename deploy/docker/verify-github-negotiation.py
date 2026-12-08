"""Public, credential-free runtime probe; no Telegram or user-state access."""
import asyncio
import json
import os
import time

from xdsh.core.public_web import PublicWebClient


async def main() -> None:
    client = PublicWebClient(proxy=os.environ.get("XDSH_TELEGRAM_PROXY_URL"))
    started = time.monotonic()
    document = await client.fetch(
        "https://api.github.com/repos/deepseek-ai/deepseek-harness/releases?per_page=1",
    )
    # Status plus JSON shape verifies negotiation; no release-version claim.
    value = json.loads(document.text)
    passed = document.status == 200 and isinstance(value, list) and not document.truncated
    print(json.dumps({"case": "github_json", "passed": passed, "status": document.status,
                      "seconds": round(time.monotonic() - started, 2)}), flush=True)
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    asyncio.run(main())
