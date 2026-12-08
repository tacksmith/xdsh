from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from xdsh.core.rate_limit import RateLimitPolicy
from xdsh.runners.dsh import DshRunner, DshRunnerConfig
from xdsh.runners.runtime import (
    DSH_NPM_VERSION,
    RuntimeMode,
    classify_runtime_command,
    materialize_profile_files,
    render_profile_patch,
    render_profile_settings,
    runtime_compatibility_report,
    validate_packaged_release_runtime,
)
from xdsh.runners.sdk import HarnessLaunch, create_official_harness


def _profile_package(tmp_path: Path, version: str = DSH_NPM_VERSION) -> Path:
    package_root = tmp_path / "node_modules/@deepseek-ai/dsh"
    lib = package_root / "lib"
    lib.mkdir(parents=True)
    (lib / "bin.js").write_text("#!/usr/bin/env node\n", encoding="utf-8")
    (package_root / "package.json").write_text(
        json.dumps({"name": "@deepseek-ai/dsh", "version": version}),
        encoding="utf-8",
    )
    return lib / "bin.js"


def test_start_retries_only_unregistered_provider_on_same_harness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from xdsh.runners.sdk import _OfficialHarnessAdapter

    class JsonRpcError(Exception):
        pass

    class Inner:
        config = types.SimpleNamespace(provider='litellm-anthropic')
        calls = 0

        def start(self) -> None:
            self.calls += 1
            if self.calls < 3:
                raise JsonRpcError('no adapter registered for provider "litellm-anthropic"')

    monkeypatch.setattr('time.sleep', lambda _: None)
    inner = Inner()
    assert _OfficialHarnessAdapter(inner).start() is True
    assert inner.calls == 3


def test_start_registration_retry_is_bounded_and_never_replays_other_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from xdsh.runners.sdk import _OfficialHarnessAdapter

    class JsonRpcError(Exception):
        pass

    class Inner:
        config = types.SimpleNamespace(provider='litellm-anthropic')
        calls = 0
        message = 'no adapter registered for provider "litellm-anthropic"'

        def start(self) -> None:
            self.calls += 1
            raise JsonRpcError(self.message)

    monkeypatch.setattr('time.sleep', lambda _: None)
    inner = Inner()
    with pytest.raises(JsonRpcError):
        _OfficialHarnessAdapter(inner).start()
    assert inner.calls == 7
    inner.calls = 0
    inner.message = 'authentication failed'
    with pytest.raises(JsonRpcError):
        _OfficialHarnessAdapter(inner).start()
    assert inner.calls == 1


def test_approval_pump_is_one_operation_and_fails_closed() -> None:
    import queue
    import threading
    import time

    from xdsh.runners.sdk import _OfficialHarnessAdapter

    class Request:
        method = "approval/request"
        id = 7
        payload = None

    class Client:
        def __init__(self) -> None:
            self.requests: queue.Queue[object] = queue.Queue()
            self.responses: list[tuple[object, object]] = []

        def next_request(self) -> object:
            item = self.requests.get(timeout=2)
            if item is None:
                raise RuntimeError("closed")
            return item

        def respond(self, request_id: object, result: object) -> None:
            self.responses.append((request_id, result))

        def respond_error(self, request_id: object, *, code: int, message: str) -> None:
            del request_id, code, message

    class Inner:
        def __init__(self) -> None:
            self.client = Client()

        def close(self) -> None:
            self.client.requests.put(None)

    inner = Inner()
    adapter = _OfficialHarnessAdapter(inner)
    assert adapter.start_approval_pump(lambda _request: "allowed-once")
    inner.client.requests.put(Request())
    deadline = time.monotonic() + 2
    while not inner.client.responses and time.monotonic() < deadline:
        threading.Event().wait(0.01)
    assert inner.client.responses == [(7, {"outcome": "allowed-once"})]

    adapter._approval_stop.set()
    inner.close()


def test_official_profile_runtime_is_classified_from_package_layout(
    tmp_path: Path,
) -> None:
    bin_js = _profile_package(tmp_path)
    command = ("node", str(bin_js), "--profile", "sdk")

    spec = classify_runtime_command(command)

    assert spec.mode is RuntimeMode.PROFILE
    assert spec.profile == "sdk"
    assert spec.version == DSH_NPM_VERSION
    assert spec.package_name == "@deepseek-ai/dsh"
    assert spec.launcher == str(bin_js)


def test_bundled_runtime_is_a_compatible_profile_launcher() -> None:
    spec = classify_runtime_command(
        (
            "/opt/sdk/runtime/deepseek-harness-sdk-runtime-macos-arm64",
        )
    )

    assert spec.mode is RuntimeMode.PROFILE
    assert spec.is_bundled
    assert spec.version is None
    report = runtime_compatibility_report(spec.command)
    assert report.ready
    assert report.reason == "bundled_runtime"


def test_legacy_demo_runtime_is_classified_but_not_a_profile() -> None:
    spec = classify_runtime_command(
        ("node", "/opt/dsh/node_modules/@deepseek-ai/dsh-sdk-jsonrpc-demo/lib/packaged-bin.js")
    )

    assert spec.mode is RuntimeMode.LEGACY
    assert not spec.is_profile
    assert spec.launcher is not None


def test_runtime_compatibility_report_explains_supported_and_future_versions(
    tmp_path: Path,
) -> None:
    bin_js = _profile_package(tmp_path, DSH_NPM_VERSION)
    compatible = runtime_compatibility_report(("node", str(bin_js), "--profile", "sdk"))
    assert compatible.ready
    assert compatible.reason == "aligned"

    future_bin = _profile_package(tmp_path / "future", "0.3.0-rc.1")
    future = runtime_compatibility_report(
        ("node", str(future_bin), "--profile", "sdk"),
    )
    assert future.status == "unsupported"
    assert future.reason == "version_not_allowlisted"

    unknown = runtime_compatibility_report(("python", "custom-dsh-runtime"))
    assert unknown.status == "unknown"
    assert unknown.reason == "unknown_launcher"


def test_stable_release_profile_accepts_only_the_pinned_runtime(
    tmp_path: Path,
) -> None:
    release_profile = tmp_path / "release_profile.json"
    release_profile.write_text(
        json.dumps(
            {
                "release": "xdsh-0.2.2-rc.5",
                "release_channel": "stable",
                "supported_dsh_runtime_versions": [DSH_NPM_VERSION],
            }
        ),
        encoding="utf-8",
    )
    bin_js = _profile_package(tmp_path, DSH_NPM_VERSION)
    validate_packaged_release_runtime(
        ("node", str(bin_js), "--profile", "sdk"),
        release_profile=release_profile,
    )

    with pytest.raises(ValueError, match="does not support DSH runtime"):
        validate_packaged_release_runtime(
            ("node", "/opt/node_modules/@deepseek-ai/dsh/lib/bin.js", "--profile", "sdk"),
            release_profile=release_profile,
        )
    with pytest.raises(ValueError, match="official runtime launcher"):
        validate_packaged_release_runtime(
            ("python", "fake-runtime.py"),
            release_profile=release_profile,
        )


def test_stable_release_profile_rejects_an_unaligned_xdsh_version(tmp_path: Path) -> None:
    release_profile = tmp_path / "release_profile.json"
    release_profile.write_text(
        json.dumps(
            {
                "release": "xdsh-0.2.2-rc.5",
                "release_channel": "stable",
                "xdsh_version": "0.1.0",
                "supported_dsh_runtime_versions": [DSH_NPM_VERSION],
            }
        ),
        encoding="utf-8",
    )
    bin_js = _profile_package(tmp_path, DSH_NPM_VERSION)

    with pytest.raises(ValueError, match="does not match the XDSH version"):
        validate_packaged_release_runtime(
            ("node", str(bin_js), "--profile", "sdk"),
            release_profile=release_profile,
        )


def test_runner_capabilities_report_the_official_package(
    tmp_path: Path,
) -> None:
    bin_js = _profile_package(tmp_path, DSH_NPM_VERSION)
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="ark-code-latest",
            runtime_command=("node", str(bin_js), "--profile", "sdk"),
        )
    )

    capabilities = runner.capabilities

    assert capabilities.runtime_package == DSH_NPM_VERSION
    assert "automatic_compaction" in capabilities.native
    assert "tool_result_pruning" in capabilities.native


def test_profile_settings_keep_credentials_as_environment_references() -> None:
    settings = render_profile_settings(
        provider="litellm-anthropic",
        model="ark-code-latest",
        base_url="http://127.0.0.1:4000",
        api_key_env="XDSH_LITELLM_API_KEY",
        context_window=262_144,
        model_max_tokens=32_768,
        reasoning_effort="medium",
        max_parallel_tool_calls=4,
        stream_idle_timeout_seconds=900,
        rate_limit_policy=RateLimitPolicy(
            max_rate_limit_retries=2,
            base_backoff_seconds=2.0,
            max_backoff_seconds=12.0,
            max_retry_after_seconds=30.0,
            jitter_ratio=0.0,
        ),
    )

    assert 'apiKeyEnv: "XDSH_LITELLM_API_KEY"' in settings
    assert "ark-code-latest" in settings
    assert "http://127.0.0.1:4000" in settings
    assert "secret" not in settings.casefold()
    assert 'reasoning: "medium"' in settings
    assert "retryPolicy:" in settings
    assert "maxRetries: 2" in settings
    assert "streamIdleTimeoutMs: 900000" in settings
    assert "initialDelayMs: 2000" in settings
    assert "maxDelayMs: 12000" in settings
    assert "agent-loop:" in settings
    assert "maxParallelToolCalls: 4" in settings


def test_profile_patch_embeds_the_provider_route() -> None:
    patch = render_profile_patch(
        Path("/state/dsh-home/xdsh-profile-settings.yaml"),
        system_prompt="You are an XDSH agent.",
        workspace_root=Path("/workspace"),
        auto_compaction_enabled=True,
        native_compaction_enabled=True,
        threshold_ratio=0.70,
        retain_ratio=0.16,
        provider="litellm-anthropic",
        model="ark-code-latest",
        base_url="http://127.0.0.1:4000",
        api_key_env="XDSH_LITELLM_API_KEY",
        context_window=262_144,
        model_max_tokens=32_768,
        reasoning_effort="off",
        max_parallel_tool_calls=4,
    )

    assert "- id: llm-pi-ai" in patch
    assert "providers:" in patch
    assert 'apiKeyEnv: "XDSH_LITELLM_API_KEY"' in patch
    assert "- id: system-prompt" in patch
    assert 'persona: "You are an XDSH agent."' in patch
    assert "- id: compaction-basic" in patch
    assert "headroomTokens: 32768" in patch


def test_rc2_cordis_declares_bounded_provider_retry_policy() -> None:
    cordis = (
        Path(__file__).parents[2] / "src/xdsh/runners/anthropic_litellm.cordis.yml"
    ).read_text(encoding="utf-8")

    assert "retryPolicy:" in cordis
    assert "XDSH_LLM_STREAM_IDLE_TIMEOUT_MS" in cordis
    assert "maxRetries: !!js Number(process.env.XDSH_RATE_LIMIT_MAX_RETRIES" in cordis
    assert "retryableCodes: [RATE_LIMIT, TIMEOUT, TRANSPORT, SERVER, EMPTY_RESPONSE]" in cordis
    assert "retryableCodes: [RATE_LIMIT, SERVER, TIMEOUT" not in cordis
    assert "?? '120000'" in cordis
    assert "initialDelayMs: !!js" in cordis
    assert (
        "maxParallelToolCalls: !!js Number(process.env.XDSH_MAX_PARALLEL_TOOL_CALLS"
        in cordis
    )
    assert "?? '4')" in cordis
    assert "maxParallelToolCalls: 8" not in cordis


def test_profile_files_are_owner_only_and_unmanaged_files_are_preserved(
    tmp_path: Path,
) -> None:
    home = tmp_path / "dsh-home"
    kwargs = dict(
        dsh_home=home,
        provider="litellm-anthropic",
        model="ark-code-latest",
        base_url="http://127.0.0.1:4000",
        api_key_env="XDSH_LITELLM_API_KEY",
        context_window=262_144,
        model_max_tokens=32_768,
        reasoning_effort="off",
        max_parallel_tool_calls=4,
        system_prompt="You are an XDSH agent.",
        workspace_root=tmp_path / "workspace",
        auto_compaction_enabled=True,
        native_compaction_enabled=True,
        threshold_ratio=0.70,
        retain_ratio=0.16,
    )
    files = materialize_profile_files(**kwargs)

    assert files.settings_path.stat().st_mode & 0o077 == 0
    assert files.patch_path.stat().st_mode & 0o077 == 0
    assert "XDSH_LITELLM_API_KEY" in files.settings_path.read_text(encoding="utf-8")
    assert "XDSH-managed" in files.patch_path.read_text(encoding="utf-8")
    assert "- id: llm-pi-ai" in files.patch_path.read_text(encoding="utf-8")

    files.settings_path.write_text("operator-owned\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unmanaged"):
        materialize_profile_files(**{**kwargs, "model": "other-model"})


def test_official_factory_passes_the_native_profile_configuration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class FakeConfig:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    class FakeHarness:
        def __init__(self, config: FakeConfig) -> None:
            captured["config"] = config

        def start(self) -> None:
            captured["started"] = int(captured.get("started", 0)) + 1

        def run(self, input: str, *, session_id: str, on_notification: object) -> object:
            del input, session_id, on_notification
            return {"final_response": "", "finish_reason": "completed", "events": []}

        def close(self) -> None:
            return None

    fake_module = types.SimpleNamespace(
        DeepSeekHarness=FakeHarness,
        DeepSeekHarnessConfig=FakeConfig,
    )
    monkeypatch.setitem(sys.modules, "deepseek_harness", fake_module)
    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")

    bin_js = _profile_package(tmp_path, DSH_NPM_VERSION)
    launch = HarnessLaunch(
        cwd=tmp_path,
        dsh_home=tmp_path / "dsh-home",
        session_root=tmp_path / "dsh-home/sessions",
        cordis=Path(__file__).parents[2] / "src/xdsh/runners/anthropic_litellm.cordis.yml",
        provider="litellm-anthropic",
        model="ark-code-latest",
        reasoning_effort="off",
        system_prompt="You are an XDSH agent.",
        context_window=262_144,
        model_max_tokens=32_768,
        max_tokens=None,
        runtime_command=("node", str(bin_js), "--profile", "sdk"),
        request_timeout_seconds=None,
        shutdown_timeout_seconds=1.0,
    )

    harness = create_official_harness(launch)
    config = captured["config"]
    assert isinstance(config, FakeConfig)
    assert captured["dsh_bin"] == str(bin_js)
    assert captured["profile"] == "sdk"
    patches = captured["patches"]
    assert isinstance(patches, tuple)
    assert str(patches[0]).endswith("xdsh-profile.patch.yml")
    assert captured["dsh_home"] == str(launch.dsh_home)
    assert (launch.dsh_home / "xdsh-profile-settings.yaml").is_file()
    settings = (launch.dsh_home / "xdsh-profile-settings.yaml").read_text(encoding="utf-8")
    assert "maxRetries: 5" in settings
    assert "initialDelayMs: 5000" in settings
    assert "maxDelayMs: 120000" in settings
    environment = captured["env"]
    assert isinstance(environment, dict)
    assert environment["XDSH_RATE_LIMIT_MAX_RETRIES"] == "5"
    assert environment["XDSH_LLM_STREAM_IDLE_TIMEOUT_MS"] == "120000"
    assert environment["XDSH_RATE_LIMIT_BASE_BACKOFF_SECONDS"] == "5.0"
    assert environment["XDSH_RATE_LIMIT_MAX_BACKOFF_SECONDS"] == "120.0"
    assert environment["XDSH_MAX_PARALLEL_TOOL_CALLS"] == "4"
    assert captured["started"] == 1
    harness.close()
