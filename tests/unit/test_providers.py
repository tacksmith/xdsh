from __future__ import annotations

import json
from pathlib import Path

import pytest

from xdsh.core.providers import (
    ProviderConnection,
    ProviderError,
    ProviderRegistry,
    ProviderWizard,
    validate_endpoint,
)


def connection(model: str = "deepseek-v4-flash") -> ProviderConnection:
    return ProviderConnection(
        model,
        "volcengine",
        "anthropic",
        "https://example.com/api",
        "ARK_KEY",
    )


def test_connection_accepts_and_normalizes_non_secret_headers() -> None:
    route = ProviderConnection(
        "m1",
        "opencode-go",
        "anthropic",
        "https://opencode.ai/inference/go/anthropic",
        "OPENCODE_GO_API_KEY",
        headers=[
            ["x-opencode-session", "session-id"],
            ["User-Agent", "xdsh/0.2.2"],
        ],
    )
    assert route.headers == (
        ("x-opencode-session", "session-id"),
        ("User-Agent", "xdsh/0.2.2"),
    )
    with pytest.raises(ProviderError, match="not allowed"):
        ProviderConnection(
            "m1",
            "opencode-go",
            "anthropic",
            "https://opencode.ai/inference/go/anthropic",
            "OPENCODE_GO_API_KEY",
            headers=[["Authorization", "Bearer synthetic"]],
        )
    with pytest.raises(ProviderError, match="Duplicate"):
        ProviderConnection(
            "m1",
            "opencode-go",
            "anthropic",
            "https://opencode.ai/inference/go/anthropic",
            "OPENCODE_GO_API_KEY",
            headers=[["X-Test", "a"], ["x-test", "b"]],
        )


def test_registration_requires_approval_and_never_replaces_existing_model(tmp_path: Path) -> None:
    registry = ProviderRegistry(tmp_path / "providers")
    with pytest.raises(ProviderError, match="confirmation"):
        registry.add(connection(), credential="synthetic-test-key")
    assert not registry.root.exists()
    registry.add(connection(), approved=True, credential="synthetic-test-key")
    assert registry.connections() == (connection(),)
    assert "synthetic-test-key" not in registry.path.read_text()
    assert registry.credential(connection(), {}) == "synthetic-test-key"
    assert registry.path.stat().st_mode & 0o077 == 0
    assert registry.secrets_path.stat().st_mode & 0o077 == 0
    with pytest.raises(ProviderError, match="already registered"):
        registry.add(connection(), approved=True, credential="another-test-key")
    assert registry.credential(connection(), {}) == "synthetic-test-key"


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://key:secret@example.com",
        "https://example.com/?key=secret",
        "https://example.com/#secret",
        "http://169.254.169.254",
        "https://10.0.0.1",
        "https://127.0.0.1@example.com",
        "https://example.com\\@127.0.0.1",
        "https://example.com/%0d%0a",
        "https://example.com\n",
        "http://localhost:4000",
        "https://service.local",
        "https://[fe80::1]",
        "https://example.com:0",
    ],
)
def test_endpoint_rejects_credential_and_private_address_confusion(url: str) -> None:
    with pytest.raises(ProviderError):
        validate_endpoint(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/anthropic",
        "http://127.0.0.1:4000",
        "http://[::1]:8000/v1",
    ],
)
def test_endpoint_supports_custom_https_and_explicit_local_models(url: str) -> None:
    assert validate_endpoint(url) == url


def test_wizard_keeps_key_volatile_until_confirmed_and_out_of_repr(tmp_path: Path) -> None:
    wizard = ProviderWizard()
    for value in ["my-provider", "openai", "http://127.0.0.1:8080/v1", "custom/model"]:
        assert wizard.advance(value) is None
    route = wizard.advance("synthetic-credential")
    assert route is not None
    assert route.model == "custom/model" and route.engine == "openai"
    assert "synthetic-credential" not in repr(wizard)
    assert "synthetic-credential" not in route.summary()
    registry = ProviderRegistry(tmp_path / "providers")
    assert registry.connections() == ()
    registry.add(route, approved=True, credential=wizard.secret)
    assert registry.credential(route, {}) == "synthetic-credential"


def test_registry_refuses_symlinks_unknown_schema_and_wildcards(tmp_path: Path) -> None:
    with pytest.raises(ProviderError):
        connection("*")
    registry = ProviderRegistry(tmp_path / "providers")
    registry.add(connection(), approved=True)
    registry.path.write_text(json.dumps({"schema_version": 1, "routes": [], "api_key": "x"}))
    with pytest.raises(ProviderError, match="schema"):
        registry.connections()
    registry.path.unlink()
    registry.path.symlink_to(tmp_path / "unrelated")
    with pytest.raises(ProviderError, match="symlink"):
        registry.connections()
