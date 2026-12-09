from __future__ import annotations

import json
import re
import stat
import sys
from pathlib import Path

import pytest

from xdsh.ops.bootstrap import (
    BootstrapError,
    choose_install_language,
    initialize_xdsh,
    parse_env_file,
    validate_xdsh_root,
)
from xdsh.ops.doctor import inspect_installation
from xdsh.ops.release import (
    _MAX_AUDIT_MESSAGES,
    audit_public_tree,
    export_public_release,
    verify_public_manifest,
)
from xdsh.telegram.service import _load_service_env


def test_fresh_install_requires_operator_model_not_maintainer_provider(tmp_path: Path) -> None:
    root = tmp_path / "portable"
    initialize_xdsh(root, mode="both", write_env=True)
    for name in ("telegram.env", "cli.env"):
        content = (root / "config" / name).read_text()
        assert "XDSH_LITELLM_MODEL=replace-with-exact-model-id" in content
        assert "XDSH_LITELLM_MODEL=ark-code-latest" not in content
    report = inspect_installation(root, mode="both")
    assert any("placeholder" in check.detail.lower() for check in report.checks)


@pytest.mark.parametrize("name", ["telegram.env.example", "NOTICE", "unknown.config"])
def test_source_scanner_cannot_be_bypassed_by_a_file_suffix(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_text("API_KEY=" + "sk-" + "SYNTHETICCANARY" * 3)
    report = audit_public_tree(tmp_path)
    assert any("credential-like value" in error for error in report.errors)


def test_setup_is_idempotent_and_never_overwrites_templates(tmp_path: Path) -> None:
    root = tmp_path / "xdsh"
    first = initialize_xdsh(root, runtime_command="/usr/local/bin/dsh-jsonrpc --stdio")
    assert "config/telegram.env.example" in first.created
    assert "config/channels.env.example" in first.created
    assert "config/settings.json" in first.created
    assert (root / "telegram/state/dsh-home").is_dir()
    assert stat.S_IMODE((root / "config/telegram.env.example").stat().st_mode) == 0o600
    assert stat.S_IMODE((root / "config/channels.env.example").stat().st_mode) == 0o600
    channels_template = (root / "config/channels.env.example").read_text(encoding="utf-8")
    assert "XDSH_QQ_APP_ID=replace-with-qq-app-id" in channels_template
    assert "XDSH_QQ_ALLOWED_USERS=replace-with-owner-openid" in channels_template
    assert stat.S_IMODE((root / "config/settings.json").stat().st_mode) == 0o600
    assert json.loads((root / "config/settings.json").read_text(encoding="utf-8")) == {
        "schema_version": 1,
        "providers": [],
        "models": [],
    }
    assert "replace-with-independent-bot-token" in (root / "config/telegram.env.example").read_text(
        encoding="utf-8"
    )
    assert "XDSH_DEFAULT_LANGUAGE=en" in (root / "config/telegram.env.example").read_text(
        encoding="utf-8"
    )
    public_env = (root / "config/telegram.env.example").read_text(encoding="utf-8")
    assert "XDSH_AUTO_COMPACT_THRESHOLD_TOKENS=64000" in public_env
    assert "XDSH_DSH_STREAM_IDLE_TIMEOUT_SECONDS=330" in public_env
    assert "XDSH_PROVIDER_STREAM_IDLE_SECONDS=300" in public_env
    with_env_root = root / "with-env"
    with_env = initialize_xdsh(with_env_root, mode="cli", write_env=True)
    assert "config/cli.env" in with_env.created
    assert "config/channels.env" in with_env.created
    assert stat.S_IMODE((with_env_root / "config/cli.env").stat().st_mode) == 0o600

    custom = root / "config/telegram.env.example"
    custom.write_text("operator-owned\n", encoding="utf-8")
    second = initialize_xdsh(root, runtime_command="/different/command")
    assert "config/telegram.env.example" in second.existing
    assert custom.read_text(encoding="utf-8") == "operator-owned\n"


def test_setup_language_selection_is_bounded_and_written_to_templates(
    tmp_path: Path,
) -> None:
    output: list[str] = []
    assert choose_install_language(read=lambda _prompt: "1", write=output.append) == "zh-TW"
    assert any("Português" in line for line in output)

    root = tmp_path / "localized"
    report = initialize_xdsh(root, mode="telegram", language="ja")
    assert report.language == "ja"
    template = (root / "config/telegram.env.example").read_text(encoding="utf-8")
    assert "XDSH_DEFAULT_LANGUAGE=ja" in template

    with pytest.raises(BootstrapError, match="language"):
        initialize_xdsh(tmp_path / "invalid", language="xx")


def test_setup_rejects_reserved_or_symlink_roots(tmp_path: Path) -> None:
    with pytest.raises(BootstrapError):
        validate_xdsh_root(Path.home())
    link = tmp_path / "link"
    target = tmp_path / "target"
    target.mkdir()
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(BootstrapError):
        validate_xdsh_root(link)


def test_dotenv_parser_does_not_execute_or_duplicate_keys(tmp_path: Path) -> None:
    path = tmp_path / "env"
    path.write_text("export FOO='bar baz'\nBAR=qux\n", encoding="utf-8")
    path.chmod(0o600)
    assert parse_env_file(path) == {"FOO": "bar baz", "BAR": "qux"}
    path.write_text("FOO=one\nFOO=two\n", encoding="utf-8")
    with pytest.raises(BootstrapError):
        parse_env_file(path)


def test_dotenv_parser_rejects_unbounded_files_and_values(tmp_path: Path) -> None:
    path = tmp_path / "env"
    path.write_bytes(b"A=" + b"x" * (64 * 1024))
    with pytest.raises(BootstrapError, match="exceeds 65536 bytes"):
        parse_env_file(path)
    path.write_text("A=" + "x" * 20_000 + "\n", encoding="utf-8")
    with pytest.raises(BootstrapError, match="unsafe value"):
        parse_env_file(path)


def test_telegram_service_can_load_owner_only_env_file(tmp_path: Path) -> None:
    path = tmp_path / "telegram.env"
    path.write_text("XDSH_LITELLM_MODEL=ark-code-latest\n", encoding="utf-8")
    path.chmod(0o600)
    assert _load_service_env(path) == {"XDSH_LITELLM_MODEL": "ark-code-latest"}
    path.chmod(0o644)
    with pytest.raises(BootstrapError, match="owner-readable"):
        _load_service_env(path)


def test_doctor_is_read_only_and_redacts_credential_values(tmp_path: Path) -> None:
    root = tmp_path / "xdsh"
    runtime = f"{sys.executable} -c \"print('0.2.2-rc.5')\""
    initialize_xdsh(root, mode="cli", runtime_command=runtime)
    secret = "independent-secret-value-that-must-not-appear"
    report = inspect_installation(
        root,
        mode="cli",
        environment={
            "XDSH_LITELLM_BASE_URL": "http://127.0.0.1:4000",
            "XDSH_LITELLM_API_KEY": secret,
            "XDSH_LITELLM_MODEL": "ark-code-latest",
            "XDSH_DSH_RUNTIME_COMMAND": runtime,
        },
        probe_runtime=True,
    )
    payload = json.dumps(report.as_dict(), ensure_ascii=False)
    assert secret not in payload
    assert report.overall in {"ok", "warn"}
    assert any(check.name == "dsh-runtime" and check.status == "ok" for check in report.checks)


def test_doctor_rejects_non_loopback_gateway_and_missing_runtime(tmp_path: Path) -> None:
    report = inspect_installation(
        tmp_path / "xdsh",
        mode="cli",
        environment={
            "XDSH_LITELLM_BASE_URL": "https://public.example.invalid",
            "XDSH_LITELLM_API_KEY": "secret",
            "XDSH_LITELLM_MODEL": "ark-code-latest",
        },
    )
    assert report.overall == "error"
    assert any(check.name == "gateway" and check.status == "error" for check in report.checks)
    assert any(check.name == "dsh-runtime" and check.status == "error" for check in report.checks)


def test_doctor_validates_settings_without_echoing_content(tmp_path: Path) -> None:
    root = tmp_path / "xdsh"
    initialize_xdsh(root, mode="cli")
    settings_path = root / "config" / "settings.json"
    marker = "private-looking-operator-label"
    settings_path.write_text(
        '{"schema_version":1,"providers":[{"id":"local","label":"' + marker + '"}],"models":[]}',
        encoding="utf-8",
    )
    report = inspect_installation(root, mode="cli", environment={})
    settings = next(check for check in report.checks if check.name == "settings")
    assert settings.status == "ok"
    assert marker not in json.dumps(report.as_dict(), ensure_ascii=False)

    settings_path.write_text('{"schema_version":1,"unknown":true}', encoding="utf-8")
    invalid = inspect_installation(root, mode="cli", environment={})
    settings = next(check for check in invalid.checks if check.name == "settings")
    assert settings.status == "error"
    assert "unknown" not in settings.detail


def test_doctor_accepts_official_jsonrpc_usage_probe_and_checks_package_version(
    tmp_path: Path,
) -> None:
    package_root = tmp_path / "node_modules/@deepseek-ai/dsh-sdk-jsonrpc-demo"
    lib = package_root / "lib"
    lib.mkdir(parents=True)
    (package_root / "package.json").write_text(
        '{"name":"@deepseek-ai/dsh-sdk-jsonrpc-demo","version":"0.2.2-rc.5"}\n',
        encoding="utf-8",
    )
    launcher = lib / "packaged-bin.js"
    launcher.write_text(
        "import sys\n"
        "print('usage: dsh-jsonrpc-agent <path/to/cordis.yml>')\n"
        "print('or set DSH_CORDIS_CONFIG=<path>')\n"
        "raise SystemExit(1)\n",
        encoding="utf-8",
    )
    runtime = f"{sys.executable} {launcher}"
    initialize_xdsh(tmp_path / "xdsh", mode="cli", runtime_command=runtime)
    report = inspect_installation(
        tmp_path / "xdsh",
        mode="cli",
        environment={
            "XDSH_LITELLM_BASE_URL": "http://127.0.0.1:4000",
            "XDSH_LITELLM_API_KEY": "key",
            "XDSH_LITELLM_MODEL": "ark-code-latest",
            "XDSH_DSH_RUNTIME_COMMAND": runtime,
        },
        probe_runtime=True,
    )
    runtime_check = next(check for check in report.checks if check.name == "dsh-runtime")
    assert runtime_check.status == "ok"
    assert "package reports validated" in runtime_check.detail


def test_doctor_accepts_alpha2_profile_launcher(tmp_path: Path) -> None:
    package_root = tmp_path / "node_modules/@deepseek-ai/dsh"
    lib = package_root / "lib"
    lib.mkdir(parents=True)
    (package_root / "package.json").write_text(
        '{"name":"@deepseek-ai/dsh","version":"0.2.2-rc.5"}\n',
        encoding="utf-8",
    )
    launcher = lib / "bin.js"
    launcher.write_text("print('0.2.2-rc.5')\n", encoding="utf-8")
    runtime = f"{sys.executable} {launcher} --profile sdk"
    initialize_xdsh(tmp_path / "xdsh", mode="cli", runtime_command=runtime)
    report = inspect_installation(
        tmp_path / "xdsh",
        mode="cli",
        environment={
            "XDSH_LITELLM_BASE_URL": "http://127.0.0.1:4000",
            "XDSH_LITELLM_API_KEY": "key",
            "XDSH_LITELLM_MODEL": "ark-code-latest",
            "XDSH_DSH_RUNTIME_COMMAND": runtime,
        },
        probe_runtime=True,
    )
    runtime_check = next(check for check in report.checks if check.name == "dsh-runtime")
    assert runtime_check.status == "ok"
    assert "0.2.2-rc.5" in runtime_check.detail


def test_doctor_cli_mode_uses_cli_environment_file(tmp_path: Path) -> None:
    root = tmp_path / "xdsh"
    initialize_xdsh(root, mode="cli", write_env=True)
    report = inspect_installation(root, mode="cli")
    assert any(check.name == "env-file" and "parsed" in check.detail for check in report.checks)
    assert not any("telegram.env is absent" in check.detail for check in report.checks)


def test_doctor_both_mode_merges_transport_files_and_rejects_conflicts(tmp_path: Path) -> None:
    root = tmp_path / "xdsh"
    initialize_xdsh(root, mode="both", write_env=True)
    telegram = root / "config/telegram.env"
    cli = root / "config/cli.env"
    telegram.write_text(
        "XDSH_TELEGRAM_BOT_TOKEN=bot\n"
        "XDSH_TELEGRAM_ALLOWED_USERS=1\n"
        "XDSH_LITELLM_BASE_URL=http://127.0.0.1:4000\n"
        "XDSH_LITELLM_API_KEY=key\n"
        "XDSH_LITELLM_MODEL=ark-code-latest\n"
        "XDSH_DSH_RUNTIME_COMMAND=/bin/true\n",
        encoding="utf-8",
    )
    cli.write_text(
        "XDSH_LITELLM_BASE_URL=http://127.0.0.1:4000\n"
        "XDSH_LITELLM_API_KEY=key\n"
        "XDSH_LITELLM_MODEL=ark-code-latest\n"
        "XDSH_DSH_RUNTIME_COMMAND=/bin/true\n",
        encoding="utf-8",
    )
    telegram.chmod(0o600)
    cli.chmod(0o600)
    merged = inspect_installation(root, mode="both")
    assert not any("conflicting values" in check.detail for check in merged.checks)
    cli.write_text(
        cli.read_text(encoding="utf-8").replace("ark-code-latest", "other"),
        encoding="utf-8",
    )
    conflict = inspect_installation(root, mode="both")
    assert any("conflicting values" in check.detail for check in conflict.checks)


def test_public_export_excludes_handoff_and_includes_packaged_skills(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[2]
    destination = tmp_path / "public"
    result = export_public_release(source, destination)
    assert result.passed, result.errors
    assert (destination / "README.md").is_file()
    assert (destination / "docs/SECURITY.md").is_file()
    assert (destination / "SECURITY.md").is_file()
    assert (destination / "docs/public/SECURITY.md").is_file()
    assert (destination / "docs/public/RELEASE-MATRIX.md").is_file()
    assert (destination / "RELEASE-MATRIX.md").is_file()
    assert (destination / "UPGRADE.md").is_file()
    assert (destination / "docs/CONTAINER.md").is_file()
    assert (destination / "docs/public/CONTAINER.md").is_file()
    assert (destination / "CONTAINER.md").is_file()
    assert (destination / "docs/public/CHANNELS.md").is_file()
    assert (destination / "CHANNELS.md").is_file()
    assert (destination / "docs/public/WSL.md").is_file()
    assert (destination / "WSL.md").is_file()
    assert (destination / "docs/public/RC2-BASELINE.md").is_file()
    assert (destination / "RC2-BASELINE.md").is_file()
    assert (destination / "RELEASE-NOTES-0.2.2-rc.5.md").is_file()
    assert (destination / "docs/public/rc2-baseline.json").is_file()
    assert (destination / "rc2-baseline.json").is_file()
    assert (destination / "scripts/wsl_install.sh").is_file()
    assert stat.S_IMODE((destination / "scripts/wsl_install.sh").stat().st_mode) == 0o755
    assert (destination / "examples/channels.env.example").is_file()
    assert (destination / "examples/telegram.env.example").is_file()
    assert (destination / "examples/settings.json.example").is_file()
    assert (destination / "docs/public/examples/telegram.env.example").is_file()
    assert (destination / "docs/public/examples/settings.json.example").is_file()
    assert (destination / "examples/settings.json.example").read_bytes() == (
        destination / "docs/public/examples/settings.json.example"
    ).read_bytes()
    assert (destination / "LICENSE").is_file()
    assert (destination / "NOTICE").is_file()
    assert (destination / "CONTRIBUTING.md").is_file()
    assert (destination / "CODE_OF_CONDUCT.md").is_file()
    assert (destination / "SUPPORT.md").is_file()
    assert (destination / "uv.lock").is_file()
    public_workflow = destination / ".github/workflows/ci.yml"
    assert public_workflow.is_file()
    workflow_text = public_workflow.read_text(encoding="utf-8")
    assert "pytest -q tests/unit" in workflow_text
    assert "matrix.python-version" in workflow_text
    assert '"3.10", "3.11", "3.12", "3.13"' in workflow_text
    assert "xdsh.ops.rate_limit_probe" in workflow_text
    assert "deploy/" not in workflow_text
    assert "scripts/verify_public_artifacts.py" not in workflow_text
    assert (destination / "tests/unit/test_version.py").is_file()
    assert (destination / "tests/unit/test_settings.py").is_file()
    assert (destination / "tests/unit/test_config_ui.py").is_file()
    assert (destination / "tests/unit/test_plugins.py").is_file()
    assert (destination / "tests/unit/test_run_guard.py").is_file()
    assert (destination / "tests/unit/test_guard_terminal_evidence.py").is_file()
    assert (destination / "tests/unit/test_numeric_acceptance.py").is_file()
    assert (destination / "tests/unit/test_method_evidence.py").is_file()
    assert (destination / "tests/unit/test_stage_evidence.py").is_file()
    assert (destination / "tests/unit/test_stage_delivery.py").is_file()
    assert (destination / "tests/unit/test_large_artifacts.py").is_file()
    assert (destination / "tests/unit/test_hdf_artifacts.py").is_file()
    assert (destination / "tests/unit/test_research_acceptance.py").is_file()
    assert (destination / "src/xdsh/ops/verify.py").is_file()
    assert (destination / "docs/public/ACCEPTANCE.md").is_file()
    assert (destination / "tests/unit/test_i18n.py").is_file()
    assert (destination / "tests/unit/test_telegram_commands.py").is_file()
    assert not (destination / "tests/unit/test_canary.py").exists()
    assert (destination / "src/xdsh/skills/xdsh-direct-execution/SKILL.md").is_file()
    assert not (destination / "HANDOFF.md").exists()
    assert not (destination / "CONTEXT.md").exists()
    assert not (destination / "deploy").exists()
    assert (destination / "PUBLIC_RELEASE.json").is_file()
    assert (destination / "src/xdsh/release_profile.json").is_file()
    assert not (destination / "src/xdsh/ops/canary.py").exists()
    public_pyproject = (destination / "pyproject.toml").read_text(encoding="utf-8")
    assert 'readme = "docs/public/README.md"' in public_pyproject
    assert 'license = "Apache-2.0"' in public_pyproject
    assert 'license-files = ["LICENSE", "NOTICE"]' in public_pyproject
    assert "xdsh-canary" not in public_pyproject
    assert 'xdsh-verify = "xdsh.ops.verify:main"' in public_pyproject
    assert '    "tests",' not in public_pyproject
    assert (destination / "docs/public/README.md").is_file()
    assert (destination / "README.zh-CN.md").is_file()
    assert (destination / "README.zh-TW.md").is_file()
    assert (destination / "docs/public/README.zh-CN.md").is_file()
    assert (destination / "docs/public/README.zh-TW.md").is_file()
    assert (destination / "COMPATIBILITY.md").is_file()
    assert (destination / "COMPATIBILITY.zh-CN.md").is_file()
    assert (destination / "COMPATIBILITY.zh-TW.md").is_file()
    assert (destination / "docs/public/COMPATIBILITY.md").is_file()
    nested_public_readme = (destination / "docs/public/README.md").read_text(encoding="utf-8")
    assert "](../../scripts/wsl_install.sh)" in nested_public_readme
    manifest = json.loads((destination / "PUBLIC_RELEASE.json").read_text(encoding="utf-8"))
    assert manifest["release"] == "xdsh-0.2.2-rc.5"
    assert manifest["release_channel"] == "stable"
    assert manifest["publication_order"] == 2
    assert manifest["xdsh_version"] == "0.2.2rc5"
    assert manifest["xdsh_version_display"] == "0.2.2-rc.5"
    assert manifest["dsh_runtime_version"] == "0.2.2-rc.5"
    assert manifest["supported_dsh_runtime_versions"] == [
        "0.2.2-rc.5",
        "0.2.2-rc.2",
    ]
    assert manifest["public_test_profile"] == "core-contracts-v1"
    assert manifest["public_test_file_count"] == 47
    assert (destination / "tests/unit/test_research_preflight.py").is_file()
    assert (destination / "tests/unit/test_research_recovery.py").is_file()
    assert (destination / "PROVIDERS.md").is_file()
    assert (destination / "docs/public/PROVIDERS.md").is_file()
    assert manifest["file_count"] >= 80
    assert all("sha256" in item for item in manifest["files"])
    public_readme = (destination / "README.md").read_text(encoding="utf-8")
    assert "install --global" not in public_readme
    assert "npm root --global" not in public_readme
    assert "](scripts/wsl_install.sh)" in public_readme
    assert "](../../scripts/wsl_install.sh)" not in public_readme
    assert "](LICENSE)" in public_readme
    assert "](../../LICENSE)" not in public_readme
    assert "](LICENSE)" in (destination / "README.zh-CN.md").read_text(encoding="utf-8")
    assert "](../../LICENSE)" in (destination / "docs/public/README.zh-CN.md").read_text(
        encoding="utf-8"
    )
    assert "dsh-npm" in public_readme
    installer = (destination / "scripts/wsl_install.sh").read_text(encoding="utf-8")
    assert 'npm install --prefix "$dsh_npm_root"' in installer
    assert "install --global" not in installer
    assert "installed_local_version" in installer
    assert 'node_bin="$(command -v node 2>/dev/null || true)"' in installer
    assert 'VALIDATED_NODE_VERSION="22.19.0"' in installer
    assert "PATH resolved to a Windows node executable" in installer
    assert 'managed_node_bin="$xdsh_root/node-download/$VALIDATED_NODE_DIR/bin/node"' in installer
    assert "XDSH_NODE_BIN" in installer
    assert 'NPM_CONFIG_LEGACY_PEER_DEPS="${NPM_CONFIG_LEGACY_PEER_DEPS:-false}"' in installer
    assert 'runtime-command "$runtime_command_text"' in installer
    assert "--language CODE" in installer
    assert 'setup_args+=(--language "$xdsh_language")' in installer
    assert 'VALIDATED_DSH_VERSION="0.2.2-rc.5"' in installer
    assert "validate_supported_version" in installer
    assert "--latest" not in installer
    assert "--profile sdk" not in installer
    assert '"@deepseek-ai/dsh@${dsh_version}"' in installer
    assert "@deepseek-ai/dsh-sdk-jsonrpc-server@${dsh_version}" in installer
    assert "@deepseek-ai/dsh-agent-spine-demo@${dsh_version}" in installer
    assert "XDSH-managed DSH wrapper" in installer
    assert 'wrapper="$wrapper_dir/dsh"' in installer
    assert 'chmod 700 "$wrapper_dir"' in installer
    assert 'mktemp "$wrapper_dir/.dsh-wrapper.XXXXXX"' in installer
    assert "Convenience DSH wrapper:" in installer
    assert installer.index('node_bin="$(command -v node 2>/dev/null || true)"') < installer.index(
        'run npm install --prefix "$dsh_npm_root"'
    )


def test_keep_awake_guide_uses_the_packaged_setup_command() -> None:
    source = Path(__file__).resolve().parents[2]
    guide = (source / "docs/public/KEEP_AWAKE.md").read_text(encoding="utf-8")
    assert "xdsh-setup --keep-awake on --write-env" in guide
    assert "xdsh-init" not in guide


def test_sdist_selection_is_explicit_and_aliases_public_docs() -> None:
    source = Path(__file__).resolve().parents[2]
    config = (source / "pyproject.toml").read_text(encoding="utf-8")
    target = re.search(
        r"\[tool\.hatch\.build\.targets\.sdist\]\n(?P<body>.*?)(?=\n\[)",
        config,
        re.DOTALL,
    )
    force = re.search(
        r"\[tool\.hatch\.build\.targets\.sdist\.force-include\]\n(?P<body>.*?)(?=\n\[)",
        config,
        re.DOTALL,
    )

    assert target is not None
    expected_selection = (
        "only-include = [\n"
        '    "pyproject.toml",\n'
        '    "src/xdsh",\n'
        '    "docs/public",\n'
        '    "examples",\n'
        '    "scripts/wsl_install.sh",\n'
        "]"
    )
    assert expected_selection in target["body"]
    assert force is not None
    assert '"docs/public/SECURITY.md" = "docs/SECURITY.md"' in force["body"]
    assert '"docs/public/CONTAINER.md" = "docs/CONTAINER.md"' in force["body"]


def test_public_export_accepts_owner_selected_license(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[2]
    license_path = tmp_path / "chosen-license.txt"
    license_path.write_text("owner-selected license\n", encoding="utf-8")
    destination = tmp_path / "public"
    result = export_public_release(
        source,
        destination,
        license_path=license_path,
    )
    assert result.passed, result.errors
    assert not result.warnings
    assert (destination / "LICENSE").read_text(encoding="utf-8") == "owner-selected license\n"
    assert (destination / "NOTICE").is_file()


def test_project_license_metadata_is_apache_and_notice_is_attributed() -> None:
    source = Path(__file__).resolve().parents[2]
    config = (source / "pyproject.toml").read_text(encoding="utf-8")
    assert 'license = "Apache-2.0"' in config
    assert 'license-files = ["LICENSE", "NOTICE"]' in config
    notice = (source / "NOTICE").read_text(encoding="utf-8")
    assert "XDSH contributors" in notice
    assert "Apache License, Version 2.0" in notice


def test_public_compatibility_matrix_pins_the_aligned_stable_pair() -> None:
    source = Path(__file__).resolve().parents[2]
    matrix = (source / "docs/public/COMPATIBILITY.md").read_text(encoding="utf-8")
    assert "xdsh-0.2.2-rc.5" in matrix
    assert "0.2.2rc5" in matrix
    assert "0.2.2-rc.5" in matrix
    assert "one supported pair only" in matrix
    assert "DSH_SDK_INCOMPATIBLE" in matrix


def test_public_export_tests_are_opt_in_and_still_audited(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[2]
    result = export_public_release(
        source,
        tmp_path / "public-with-tests",
        include_tests=True,
    )
    assert not result.passed
    assert any("credential-like" in error for error in result.errors)


def test_public_audit_rejects_credentials_and_private_paths(tmp_path: Path) -> None:
    root = tmp_path / "public"
    (root / "src/xdsh").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "examples").mkdir()
    (root / "README.md").write_text("public\n", encoding="utf-8")
    (root / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (root / "src/xdsh/__init__.py").write_text("__version__='0'\n", encoding="utf-8")
    (root / "docs/SECURITY.md").write_text("safe\n", encoding="utf-8")
    (root / "examples/telegram.env.example").write_text(
        "TOKEN=replace-with-token\n",
        encoding="utf-8",
    )
    (root / "HANDOFF.md").write_text("private\n", encoding="utf-8")
    (root / "deploy").mkdir()
    (root / "deploy/private.txt").write_text("private\n", encoding="utf-8")
    (root / "src/xdsh/__pycache__").mkdir()
    (root / "src/xdsh/__pycache__/module.pyc").write_bytes(b"bytecode")
    (root / "leaked.txt").write_text(
        "Authorization=sk-live-12345678901234567890\n",
        encoding="utf-8",
    )
    result = audit_public_tree(root)
    assert not result.passed
    assert any("private path" in error for error in result.errors)
    assert any("__pycache__" in error for error in result.errors)
    assert any("credential-like" in error for error in result.errors)


def test_public_audit_bounds_error_storm_diagnostics(tmp_path: Path) -> None:
    root = tmp_path / "public"
    root.mkdir()
    for index in range(_MAX_AUDIT_MESSAGES + 40):
        (root / f"secret-{index}.env").write_text("PLACEHOLDER=ok\n", encoding="utf-8")

    result = audit_public_tree(root)

    assert not result.passed
    assert len(result.errors) <= _MAX_AUDIT_MESSAGES
    assert any("additional errors omitted" in error for error in result.errors)
    assert sum(len(error) for error in result.errors) <= 12_000


def test_public_audit_rejects_symlink_root(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "public"
    link.symlink_to(target, target_is_directory=True)
    result = audit_public_tree(link)
    assert not result.passed
    assert "staging root is a symlink" in result.errors


def test_public_export_fails_closed_on_source_symlink(tmp_path: Path) -> None:
    source = tmp_path / "source"
    (source / "src/xdsh").mkdir(parents=True)
    outside = tmp_path / "outside.py"
    outside.write_text("print('outside')\n", encoding="utf-8")
    (source / "src/xdsh/leaked.py").symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        export_public_release(source, tmp_path / "public", include_tests=False)


def test_public_manifest_verifies_file_set_and_hashes(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[2]
    destination = tmp_path / "public"
    export_public_release(source, destination)
    result = verify_public_manifest(destination)
    assert result.passed, result.errors
    assert not any("mismatch" in error for error in result.errors)

    readme = destination / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8") + "tampered\n", encoding="utf-8")
    tampered = verify_public_manifest(destination)
    assert not tampered.passed
    assert any("SHA-256 mismatch: README.md" in error for error in tampered.errors)


def test_public_manifest_rejects_path_traversal_and_self_hash(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[2]
    destination = tmp_path / "public"
    export_public_release(source, destination)
    manifest_path = destination / "PUBLIC_RELEASE.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["files"][0]["path"] = "../outside"
    payload["files"].append({"path": "PUBLIC_RELEASE.json", "sha256": "0" * 64})
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    result = verify_public_manifest(destination)
    assert not result.passed
    assert any("unsafe path" in error for error in result.errors)
    assert any("must not hash itself" in error for error in result.errors)


def test_public_manifest_rejects_a_different_runtime_release_contract(
    tmp_path: Path,
) -> None:
    source = Path(__file__).resolve().parents[2]
    destination = tmp_path / "public"
    export_public_release(source, destination)
    manifest_path = destination / "PUBLIC_RELEASE.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["dsh_runtime_version"] = "9.9.9"
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")

    result = verify_public_manifest(destination)

    assert not result.passed
    assert "PUBLIC_RELEASE.json release contract mismatch: dsh_runtime_version" in result.errors


def test_public_manifest_rejects_a_different_public_test_contract(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[2]
    destination = tmp_path / "public"
    export_public_release(source, destination)
    manifest_path = destination / "PUBLIC_RELEASE.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["public_test_file_count"] = 1
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")

    result = verify_public_manifest(destination)

    assert not result.passed
    assert (
        "PUBLIC_RELEASE.json public test contract mismatch: public_test_file_count" in result.errors
    )
