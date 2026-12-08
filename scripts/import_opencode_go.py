#!/usr/bin/env python3
"""Import OpenCode Go models into an XDSH providers root and settings file.

The model catalog is the public OpenCode Go endpoint. Only chat models with a
protocol XDSH can bridge are registered. Per-model context/output limits and
the official reasoning effort tiers are copied into settings.json.

Usage:
  .venv/bin/python scripts/import_opencode_go.py \
      --root ~/.xdsh-02 --credential-env OPENCODE_GO_API_KEY
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
import uuid
from pathlib import Path

from xdsh.core.providers import ProviderConnection
from xdsh.core.settings import (
    JsonSettingsStore,
    ModelSettings,
    ProviderSettings,
    XdshSettings,
)

CATALOG_URL = "https://opencode.ai/zen/go/v1/models"
# OpenCode documents that every text model also works through the other APIs;
# Console translates them. XDSH's gateway is Anthropic-Messages native, so use
# that endpoint for every chat model.
ANTHROPIC_BASE = "https://opencode.ai/inference/go/anthropic"


def _load_catalog(path: Path | None) -> list[dict[str, object]]:
    if path is not None:
        return list(json.loads(path.read_text(encoding="utf-8"))["data"])
    with urllib.request.urlopen(CATALOG_URL, timeout=30) as response:
        return list(json.loads(response.read())["data"])


def _is_free(item: dict[str, object]) -> bool:
    cost = item.get("cost") if isinstance(item.get("cost"), dict) else {}
    text = cost.get("text") if isinstance(cost.get("text"), dict) else {}
    price_in = None
    price_out = None
    if isinstance(text.get("input"), dict):
        price_in = text["input"].get("price")
    if isinstance(text.get("output"), dict):
        price_out = text["output"].get("price")
    return price_in == 0 and price_out == 0


def _routes(
    models: list[dict[str, object]],
    provider: str,
    credential_env: str,
    *,
    split_free: bool,
    include_free: bool = True,
):
    session = str(
        uuid.uuid5(uuid.NAMESPACE_URL, f"https://opencode.ai/inference/go/{provider}")
    )
    headers = (
        ("x-opencode-session", session),
        ("User-Agent", "xdsh/0.2.2"),
    )
    routes: list[ProviderConnection] = []
    settings: list[ModelSettings] = []
    skipped: list[tuple[str, str]] = []
    for item in models:
        model_id = str(item.get("id") or "")
        if item.get("type") != "chat":
            skipped.append((model_id, "non-chat"))
            continue
        if not include_free and _is_free(item):
            skipped.append((model_id, "free-disabled"))
            continue
        group = (
            f"{provider}-free"
            if split_free and _is_free(item)
            else f"{provider}-paid"
            if split_free
            else provider
        )
        try:
            routes.append(
                ProviderConnection(
                    model=model_id,
                    provider=group,
                    engine="anthropic",
                    base_url=ANTHROPIC_BASE,
                    credential_env=credential_env,
                    headers=headers,
                )
            )
        except ValueError as error:
            skipped.append((model_id, f"invalid-route:{error}"))
            continue

        capabilities = item.get("capabilities") or {}
        reasoning = capabilities.get("reasoning") or {}
        efforts = reasoning.get("effort") if isinstance(reasoning, dict) else None
        efforts = tuple(
            effort
            for effort in (efforts or ())
            if isinstance(effort, str)
            and effort in {"minimal", "low", "medium", "high", "xhigh", "max"}
        )
        limit = item.get("limit") or {}
        modalities = item.get("modalities") or {}
        inputs = modalities.get("input") or []
        tools = (capabilities.get("tools") or {}).get("supported")
        settings.append(
            ModelSettings(
                id=model_id,
                provider=group,
                reasoning=bool(efforts) if efforts else None,
                reasoning_efforts=efforts or None,
                context_window_tokens=(
                    int(limit["context"]) if isinstance(limit.get("context"), int) else None
                ),
                max_output_tokens=(
                    min(int(limit["output"]), 2_000_000)
                    if isinstance(limit.get("output"), int) and limit["output"] > 0
                    else None
                ),
                thinking=bool(efforts) if efforts else None,
                tools=bool(tools) if tools is not None else None,
                vision=any(
                    isinstance(modality, str) and modality.startswith("image/")
                    for modality in inputs
                ),
                audio=any(
                    isinstance(modality, str) and modality.startswith("audio/")
                    for modality in inputs
                ),
                structured_output=(
                    bool(capabilities.get("structured_output"))
                    if capabilities.get("structured_output") is not None
                    else None
                ),
            )
        )
    unique = {model.id for model in settings}
    routes = [route for route in routes if route.model in unique]
    return routes, settings, skipped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--provider", default="opencode-go")
    parser.add_argument("--credential-env", default="OPENCODE_GO_API_KEY")
    parser.add_argument("--catalog", type=Path, default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument(
        "--single-group",
        action="store_true",
        help="keep one provider group instead of Free/Paid",
    )
    parser.add_argument(
        "--no-free",
        action="store_true",
        help="skip zero-cost models (mirror a disabled Free Models toggle)",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    root = args.root.expanduser().resolve()
    providers = root / "config" / "providers"
    providers.mkdir(mode=0o700, parents=True, exist_ok=True)
    split_free = not args.single_group
    routes, models, skipped = _routes(
        _load_catalog(args.catalog),
        args.provider,
        args.credential_env,
        split_free=split_free,
        include_free=not args.no_free,
    )
    group_ids = (
        {args.provider, f"{args.provider}-free", f"{args.provider}-paid"}
        if split_free
        else {args.provider}
    )

    connections_path = providers / "connections.json"
    existing_routes: list[dict[str, object]] = []
    if connections_path.is_file():
        document = json.loads(connections_path.read_text(encoding="utf-8"))
        existing_routes = [
            route
            for route in document.get("routes", [])
            if route.get("provider") not in group_ids
        ]
    payload = {
        "schema_version": 1,
        "routes": [
            *existing_routes,
            *[
                {
                    "model": route.model,
                    "provider": route.provider,
                    "engine": route.engine,
                    "base_url": route.base_url,
                    "credential_env": route.credential_env,
                    "api_version": route.api_version,
                    "headers": [list(pair) for pair in route.headers],
                }
                for route in routes
            ],
        ],
    }
    temporary = connections_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, connections_path)

    settings_path = root / "config" / "settings.json"
    store = JsonSettingsStore(settings_path)
    previous = store.load() if settings_path.is_file() else XdshSettings()
    kept_models = tuple(
        model for model in previous.models if model.provider not in group_ids
    )
    kept_providers = tuple(
        provider for provider in previous.providers if provider.id not in group_ids
    )
    new_providers = (
        (
            ProviderSettings(id=f"{args.provider}-free", label="OpenCode Go · Free"),
            ProviderSettings(id=f"{args.provider}-paid", label="OpenCode Go · Paid"),
        )
        if split_free
        else (ProviderSettings(id=args.provider, label="OpenCode Go"),)
    )
    store.save(
        XdshSettings(
            default_model=previous.default_model,
            providers=(*kept_providers, *new_providers),
            models=(*kept_models, *models),
        )
    )

    credential_written = False
    if args.api_key:
        secrets_path = providers / "provider-secrets.env"
        lines = []
        if secrets_path.is_file():
            lines = [
                line
                for line in secrets_path.read_text(encoding="utf-8").splitlines()
                if not line.startswith(f"{args.credential_env}=")
            ]
        lines.append(f"{args.credential_env}={args.api_key}")
        secrets_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.chmod(secrets_path, 0o600)
        credential_written = True

    summary = {
        "models": len(models),
        "routes": len(routes),
        "free_models": sum(
            1 for model in models if model.provider.endswith("-free")
        ),
        "paid_models": sum(
            1 for model in models if model.provider.endswith("-paid")
        ),
        "skipped": skipped,
        "credential_env": args.credential_env,
        "credential_written": credential_written,
        "root": str(root),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2 if not args.json else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
