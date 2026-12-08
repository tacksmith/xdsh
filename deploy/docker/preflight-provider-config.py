"""Credential-safe check for Hermes-style provider grouping."""

from __future__ import annotations

import asyncio
import json
import os

from xdsh.core.models import LiteLlmModelCatalog, parse_model_provider_aliases


async def _run() -> dict[str, object]:
    base_url = os.environ["XDSH_LITELLM_BASE_URL"]
    aliases = parse_model_provider_aliases(os.environ.get("XDSH_MODEL_PROVIDER_ALIASES", ""))
    directory = await LiteLlmModelCatalog(base_url, provider_aliases=aliases).snapshot()
    providers = [
        {"id": provider.id, "models": list(provider.models)}
        for provider in directory.providers
    ]
    required = {"local-llama", "volc-coding"}
    present = {provider["id"] for provider in providers}
    return {
        "status": "passed" if required.issubset(present) else "degraded",
        "provider_count": len(providers),
        "model_count": len(directory.models),
        "providers": providers,
        "required_provider_ids": sorted(required),
    }


def main() -> int:
    try:
        result = asyncio.run(_run())
    except (KeyError, ValueError, RuntimeError):
        # Keep configuration/transport failures credential-free and machine-readable.
        print(json.dumps({"status": "failed", "error": "configuration_or_catalog"}))
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
