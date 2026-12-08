"""Credential-safe live check that catalogued LiteLLM routes execute."""

from __future__ import annotations

import asyncio
import json
import os

from xdsh.core.models import (
    LiteLlmExecutionProbe,
    LiteLlmModelCatalog,
    ModelAvailability,
    ProbedModelCatalog,
)


async def _run() -> dict[str, object]:
    base_url = os.environ["XDSH_LITELLM_BASE_URL"]
    selected_model = os.environ["XDSH_LITELLM_MODEL"]
    catalog = ProbedModelCatalog(
        LiteLlmModelCatalog(base_url),
        LiteLlmExecutionProbe(base_url, timeout_seconds=20.0),
        ttl_seconds=60.0,
    )
    directory = await catalog.snapshot()
    health = tuple(directory.health_for(model) for model in directory.models)
    selected = directory.health_for(selected_model)
    counts = {
        availability.value: sum(
            item.availability is availability for item in health
        )
        for availability in ModelAvailability
    }
    return {
        "passed": selected.availability is ModelAvailability.AVAILABLE,
        "provider_count": len(directory.providers),
        "model_count": len(directory.models),
        "counts": counts,
        "selected": {
            "model": selected.model,
            "availability": selected.availability.value,
            "detail": selected.detail,
        },
        "routes": [
            {
                "model": item.model,
                "availability": item.availability.value,
                "detail": item.detail,
            }
            for item in health
        ],
    }


def main() -> int:
    result = asyncio.run(_run())
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["passed"] is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
