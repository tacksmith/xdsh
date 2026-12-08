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
from pathlib import Path

from xdsh.core.providers import ProviderConnection
from xdsh.core.settings import (
    JsonSettingsStore,
    ModelSettings,
    ProviderSettings,
    XdshSettings,
)

CATALOG_URL = "https://opencode.ai/zen/go/v1/models"
PROTOCOLS = (
    ("chat-completions", "openai"),
    ("messages", "anthropic"),
    ("generate-content", "gemini"),
)


def _load_catalog(path: Path | None) -> list[dict[str, object]]:
    if path is not None:
        return list(json.loads(path.read_text(encoding="utf-8"))["data"])
    with urllib.request.urlopen(CATALOG_URL, timeout=30) as response:
        return list(json.loads(response.read())["data"])


def _routes(models: list[dict[str, object]], provider: str, credential_env: str):
    routes: list[ProviderConnection] = []
    settings: list[ModelSettings] = []
    skipped: list[tuple[str, str]] = []
    for item in models:
        model_id = str(item.get("id") or "")
        if item.get("type") != "chat":
            skipped.append((model_id, "non-chat"))
            continue
        api = item.get("api") if isinstance(item.get("api"), dict) else {}
        selected = next(
            ((name, engine) for name, engine in PROTOCOLS if name in api),
            None,
        )
        if selected is None:
            skipped.append((model_id, "unsupported-protocol"))
            continue
        protocol, engine = selected
        spec = api.get(protocol) if isinstance(api.get(protocol), dict) else {}
        base_url = spec.get("base_url")
        if not isinstance(base_url, str) or not base_url:
            skipped.append((model_id, "missing-base-url"))
            continue
        try:
            routes.append(
                ProviderConnection(
                    model=model_id,
                    provider=provider,
                    engine=engine,
                    base_url=base_url,
                    credential_env=credential_env,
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
                provider=provider,
                reasoning=bool(efforts) if efforts else None,
                reasoning_efforts=efforts or None,
                context_window_tokens=(
                    int(limit["context"]) if isinstance(limit.get("context"), int) else None
                ),
                max_output_tokens=(
                    int(limit["output"])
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
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    root = args.root.expanduser().resolve()
    providers = root / "config" / "providers"
    providers.mkdir(mode=0o700, parents=True, exist_ok=True)
    routes, models, skipped = _routes(
        _load_catalog(args.catalog), args.provider, args.credential_env
    )

    connections_path = providers / "connections.json"
    existing_routes: list[dict[str, object]] = []
    if connections_path.is_file():
        document = json.loads(connections_path.read_text(encoding="utf-8"))
        existing_routes = [
            route
            for route in document.get("routes", [])
            if route.get("provider") != args.provider
        ]
    payload = {
        "schema_version": 1,
        "routes": [
            {
                "model": route.model,
                "provider": route.provider,
                "engine": route.engine,
                "base_url": route.base_url,
                "credential_env": route.credential_env,
                "api_version": route.api_version,
            }
            for route in (*existing_routes, *routes)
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
        model for model in previous.models if model.provider != args.provider
    )
    kept_providers = tuple(
        provider for provider in previous.providers if provider.id != args.provider
    )
    store.save(
        XdshSettings(
            default_model=previous.default_model,
            providers=(
                *kept_providers,
                ProviderSettings(id=args.provider, label="OpenCode Go"),
            ),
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
        "skipped": skipped,
        "credential_env": args.credential_env,
        "credential_written": credential_written,
        "root": str(root),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2 if not args.json else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
