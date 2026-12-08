"""Run the bounded fresh-install matrix for public XDSH archives.

This maintainer-only check exercises both the wheel and source distribution in
new virtual environments.  It never starts DSH, calls LiteLLM, contacts
Telegram, or touches a production state root.  Use ``--offline`` only when the
required build/runtime wheels are already available in the local installer
cache; normal CI runs may resolve the pinned dependencies from the index.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent

from xdsh.version import DSH_COMPATIBLE_VERSION, XDSH_VERSION


class MatrixError(RuntimeError):
    """A bounded installation-matrix check failed."""


# These commands are part of the frozen RC2 public contract.  Later releases
# may add operational entry points (for example ``xdsh-canary``); the matrix
# must not retroactively make an older, hash-locked archive fail.  New entry
# points are checked when the installed distribution actually declares them.
_BASE_ENTRY_POINTS = (
    "xdsh-setup",
    "xdsh-doctor",
    "xdsh-release",
    "xdsh",
    "xdsh-jobs",
    "xdsh-telegram",
    "xdsh-channels",
    "xdsh-channel-serve",
)
_OPTIONAL_ENTRY_POINTS = ("xdsh-canary", "xdsh-config", "xdsh-qq")


@dataclass(frozen=True, slots=True)
class MatrixCase:
    """One archive result without command output or credentials."""

    artifact: str
    passed: bool
    checks: tuple[str, ...]
    error: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "artifact": self.artifact,
            "passed": self.passed,
            "checks": list(self.checks),
            "error": self.error,
        }


def _safe_environment(extra_paths: Sequence[Path] = ()) -> dict[str, str]:
    """Keep installer/probe subprocesses free of credential-like variables."""

    blocked = ("TOKEN", "API_KEY", "PASSWORD", "SECRET", "AUTH")
    result = {
        key: value
        for key, value in os.environ.items()
        if not any(marker in key.upper() for marker in blocked)
    }
    result.update(
        {
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_INPUT": "1",
            "PYTHONNOUSERSITE": "1",
            "PYTHONUNBUFFERED": "1",
        }
    )
    if extra_paths:
        inherited = result.get("PYTHONPATH", "")
        paths = [str(path.expanduser().resolve()) for path in extra_paths]
        if inherited:
            paths.append(inherited)
        result["PYTHONPATH"] = os.pathsep.join(paths)
    return result


def _declared_console_scripts(
    python: Path,
    *,
    environment: Mapping[str, str],
) -> frozenset[str]:
    """Read the installed package's declared console scripts in a fresh venv.

    The query runs inside the venv so a cached/editable XDSH on ``PYTHONPATH``
    cannot make the matrix infer capabilities from the wrong distribution.
    Only names are returned; no package payload or environment values are
    printed.
    """

    completed = _run(
        "read installed entry-point metadata",
        [
            str(python),
            "-c",
            (
                "import importlib.metadata as m, json; "
                "d=m.distribution('xdsh'); "
                "print(json.dumps(sorted(ep.name for ep in d.entry_points "
                "if ep.group == 'console_scripts')))"
            ),
        ],
        environment=environment,
        timeout=30.0,
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise MatrixError("installed entry-point metadata is not valid JSON") from error
    if not isinstance(payload, list) or any(not isinstance(item, str) for item in payload):
        raise MatrixError("installed entry-point metadata has an unexpected shape")
    return frozenset(payload)


def _installed_xdsh_version(
    python: Path,
    *,
    environment: Mapping[str, str],
) -> str:
    """Read the distribution version from the fresh environment only."""

    completed = _run(
        "read installed XDSH version",
        [
            str(python),
            "-c",
            "import importlib.metadata as m; print(m.version('xdsh'))",
        ],
        environment=environment,
        timeout=30.0,
    )
    value = completed.stdout.strip()
    if value != XDSH_VERSION:
        raise MatrixError(
            f"installed XDSH version {value or 'unknown'} does not match {XDSH_VERSION}"
        )
    return value


def _optional_entry_point_names(declared: frozenset[str]) -> tuple[str, ...]:
    """Return only newer entry points advertised by this artifact."""

    return tuple(name for name in _OPTIONAL_ENTRY_POINTS if name in declared)


def _run(
    label: str,
    argv: Sequence[str],
    *,
    environment: Mapping[str, str],
    timeout: float = 180.0,
    expected: tuple[int, ...] = (0,),
) -> subprocess.CompletedProcess[str]:
    try:
        completed = subprocess.run(
            list(argv),
            env=dict(environment),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise MatrixError(f"{label} unavailable: {type(error).__name__}") from error
    if completed.returncode not in expected:
        detail = _bounded_process_detail(completed)
        suffix = f": {detail}" if detail else ""
        raise MatrixError(f"{label} exited {completed.returncode}{suffix}")
    return completed


def _bounded_process_detail(completed: subprocess.CompletedProcess[str]) -> str:
    """Keep installation failures actionable without echoing credential-like text."""

    raw = (completed.stderr or completed.stdout or "").strip()
    if not raw:
        return ""
    lines = raw.splitlines()[-3:]
    detail = " | ".join(line.strip() for line in lines if line.strip())
    detail = re.sub(
        r"(?i)(token|secret|password|api[_-]?key)=\S+",
        r"\1=<redacted>",
        detail,
    )
    return detail[:800]


def _json_command(
    label: str,
    argv: Sequence[str],
    *,
    environment: Mapping[str, str],
    expected: tuple[int, ...] = (0,),
) -> dict[str, object]:
    completed = _run(label, argv, environment=environment, expected=expected)
    try:
        decoded = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise MatrixError(f"{label} returned malformed JSON") from error
    if not isinstance(decoded, dict):
        raise MatrixError(f"{label} returned a non-object JSON value")
    return decoded


def _venv_python(venv: Path) -> Path:
    candidate = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not candidate.is_file():
        raise MatrixError("fresh virtual environment has no Python executable")
    return candidate


def _site_packages(python: Path, *, environment: Mapping[str, str]) -> Path:
    """Locate the fresh venv's site-packages without importing project code."""

    completed = _run(
        "locate fresh site-packages",
        [
            str(python),
            "-c",
            "import sysconfig; print(sysconfig.get_path('purelib'))",
        ],
        environment=environment,
        timeout=30.0,
    )
    path = Path(completed.stdout.strip()).expanduser()
    if not path.is_dir():
        raise MatrixError("fresh virtual environment site-packages is missing")
    return path


def _install(
    artifact: Path,
    *,
    python: Path,
    environment: Mapping[str, str],
    offline: bool,
    no_deps: bool,
) -> None:
    argv = [
        str(python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "--ignore-installed",
    ]
    if offline:
        argv.extend(("--no-index", "--no-build-isolation"))
    if no_deps:
        argv.append("--no-deps")
    argv.append(str(artifact))
    _run(f"install {artifact.name}", argv, environment=environment, timeout=300.0)


def _write_matrix_environment(path: Path, *, runtime_command: str) -> dict[str, str]:
    values = {
        "XDSH_LITELLM_BASE_URL": "http://127.0.0.1:4000",
        "XDSH_LITELLM_API_KEY": "matrix-independent-key",
        "XDSH_LITELLM_MODEL": "ark-code-latest",
        "XDSH_DSH_RUNTIME_COMMAND": runtime_command,
        "XDSH_DSH_PLUGIN_COMMAND": "dsh",
        "XDSH_TELEGRAM_BOT_TOKEN": "matrix-independent-bot-token",
        "XDSH_TELEGRAM_ALLOWED_USERS": "7",
    }
    lines = [f"{key}={shlex.quote(value)}" for key, value in sorted(values.items())]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return values


def _run_plugin_inventory_probe(
    python: Path,
    *,
    environment: Mapping[str, str],
    dsh_home: Path,
) -> None:
    """Exercise the packaged ``/plugins`` read path in a fresh venv.

    The probe creates one synthetic profile below the case root and passes a
    read-only manager to the installed CLI. It does not invoke a package
    manager or contact DSH; mutation remains covered by the hermetic approval
    tests. Keeping this check inside the install matrix catches exports that
    accidentally omit the plugin bridge module or its profile parser.
    """

    profile = dsh_home / "profiles" / "xdsh"
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    manifest = {
        "name": "dsh-profile-xdsh",
        "dependencies": {"@acme/dsh-tool": "1.2.3"},
        "dsh": {"profile": {"bundles": ["@acme/dsh-tool"]}},
    }
    manifest_path = profile / "package.json"
    manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
    manifest_path.chmod(0o600)
    probe = dedent(
        """
        import asyncio
        import io
        import sys
        from pathlib import Path

        from xdsh.core.plugins import DshPluginManager, PluginControl
        from xdsh.ops.cli import CliConfig, InteractiveCli

        class Runner:
            async def close(self):
                return

        async def check():
            home = Path(sys.argv[1])
            base = home.parent
            manager = DshPluginManager(
                home,
                dsh_command=None,
                default_profile="xdsh",
            )
            output = io.StringIO()
            config = CliConfig(
                state_root=base / "state",
                workspace_root=base / "workspaces",
                dsh_home=home,
                litellm_base_url="http://127.0.0.1:4000",
                model="ark-code-latest",
                runtime_command=("dsh",),
            )
            app = InteractiveCli(
                config,
                runner=Runner(),
                output=output,
                progress_output=io.StringIO(),
                plugin_control=PluginControl(manager),
            )
            try:
                if not await app.handle_command("/plugins list"):
                    raise AssertionError("plugins command unexpectedly stopped the CLI")
                if "@acme/dsh-tool@1.2.3" not in output.getvalue():
                    raise AssertionError("installed CLI did not expose profile inventory")
            finally:
                await app.close()

        asyncio.run(check())
        print("plugin-inventory-ok")
        """
    ).strip()
    _run(
        "installed /plugins inventory",
        [str(python), "-c", probe, str(dsh_home)],
        environment=environment,
        timeout=30.0,
    )


def _run_case(
    artifact: Path,
    *,
    base_python: Path,
    work_root: Path,
    offline: bool,
    no_deps: bool,
    allow_missing_sdk: bool,
    dependency_paths: Sequence[Path],
) -> MatrixCase:
    checks: list[str] = []
    try:
        environment = _safe_environment(dependency_paths)
        case_root = work_root / artifact.stem.replace(".", "-")
        case_root.mkdir(mode=0o700)
        venv = case_root / "venv"
        _run(
            f"create {artifact.name} venv",
            [str(base_python), "-m", "venv", str(venv)],
            environment=environment,
            timeout=120.0,
        )
        python = _venv_python(venv)
        _install(
            artifact,
            python=python,
            environment=environment,
            offline=offline,
            no_deps=no_deps,
        )
        checks.append("fresh-install")
        # Put the freshly installed package ahead of any dependency path.  A
        # maintainer may point at a cached SDK venv whose site-packages also
        # contains an older editable XDSH; allowing that path to win would
        # make entry-point checks exercise the wrong package revision.
        runtime_environment = _safe_environment(
            (_site_packages(python, environment=environment), *dependency_paths)
        )
        _installed_xdsh_version(python, environment=runtime_environment)
        checks.append("version-alignment")

        setup_root = case_root / "xdsh-root"
        setup_exe = venv / ("Scripts/xdsh-setup.exe" if os.name == "nt" else "bin/xdsh-setup")
        doctor_exe = venv / ("Scripts/xdsh-doctor.exe" if os.name == "nt" else "bin/xdsh-doctor")
        release_exe = venv / ("Scripts/xdsh-release.exe" if os.name == "nt" else "bin/xdsh-release")
        cli_exe = venv / ("Scripts/xdsh.exe" if os.name == "nt" else "bin/xdsh")
        jobs_exe = venv / ("Scripts/xdsh-jobs.exe" if os.name == "nt" else "bin/xdsh-jobs")
        telegram_exe = venv / (
            "Scripts/xdsh-telegram.exe" if os.name == "nt" else "bin/xdsh-telegram"
        )
        channels_exe = venv / (
            "Scripts/xdsh-channels.exe" if os.name == "nt" else "bin/xdsh-channels"
        )
        channel_serve_exe = venv / (
            "Scripts/xdsh-channel-serve.exe"
            if os.name == "nt"
            else "bin/xdsh-channel-serve"
        )
        canary_exe = venv / (
            "Scripts/xdsh-canary.exe" if os.name == "nt" else "bin/xdsh-canary"
        )
        config_exe = venv / (
            "Scripts/xdsh-config.exe" if os.name == "nt" else "bin/xdsh-config"
        )
        qq_exe = venv / (
            "Scripts/xdsh-qq.exe" if os.name == "nt" else "bin/xdsh-qq"
        )
        declared_entry_points = _declared_console_scripts(
            python,
            environment=runtime_environment,
        )
        missing_base = sorted(set(_BASE_ENTRY_POINTS).difference(declared_entry_points))
        if missing_base:
            raise MatrixError(
                "installed distribution omits frozen entry points: "
                + ", ".join(missing_base)
            )
        required_executables = (
            setup_exe,
            doctor_exe,
            release_exe,
            cli_exe,
            jobs_exe,
            telegram_exe,
            channels_exe,
            channel_serve_exe,
        )
        optional_names = _optional_entry_point_names(declared_entry_points)
        optional_executables = tuple(
            executable
            for name, executable in (
                ("xdsh-canary", canary_exe),
                ("xdsh-config", config_exe),
            )
            if name in optional_names
        )
        for executable in (*required_executables, *optional_executables):
            if not executable.is_file():
                raise MatrixError(f"installed entry point is missing: {executable.name}")
        setup = _json_command(
            "xdsh-setup",
            [str(setup_exe), "--root", str(setup_root), "--mode", "both", "--write-env", "--json"],
            environment=runtime_environment,
        )
        if setup.get("mode") != "both":
            raise MatrixError("xdsh-setup did not select both transports")
        checks.append("setup")

        runtime_stub = case_root / "dsh-version-stub.py"
        runtime_stub.write_text(
            f"import sys\nprint('{DSH_COMPATIBLE_VERSION}')\n",
            encoding="utf-8",
        )
        runtime_command = shlex.join((str(base_python), str(runtime_stub)))
        matrix_env_file = case_root / "matrix.env"
        matrix_values = _write_matrix_environment(
            matrix_env_file,
            runtime_command=runtime_command,
        )
        doctor = _json_command(
            "xdsh-doctor rc2",
            [
                str(doctor_exe),
                "--root",
                str(setup_root),
                "--mode",
                "both",
                "--env-file",
                str(matrix_env_file),
                "--probe-runtime",
                "--strict",
                "--json",
            ],
            environment=runtime_environment,
            expected=(0, 1) if allow_missing_sdk else (0,),
        )
        if doctor.get("overall") != "ok":
            if not allow_missing_sdk:
                raise MatrixError("xdsh-doctor did not pass the rc.2 configuration gate")
        doctor_checks = doctor.get("checks")
        if not isinstance(doctor_checks, list) or not all(
            isinstance(item, dict) for item in doctor_checks
        ):
            raise MatrixError("xdsh-doctor returned malformed checks")
        runtime_check = next(
            (item for item in doctor_checks if item.get("name") == "dsh-runtime"),
            None,
        )
        if not isinstance(runtime_check, dict) or runtime_check.get("status") != "ok":
            raise MatrixError("rc.2 runtime probe did not pass")
        sdk = doctor.get("sdk")
        if not allow_missing_sdk and (
            not isinstance(sdk, dict) or sdk.get("version") != "0.2.2rc2"
        ):
            raise MatrixError("installed Python SDK is outside the pinned rc.2 pairing")
        checks.append("doctor-rc2")

        drift_stub = case_root / "dsh-version-drift.py"
        drift_stub.write_text("print('0.2.0')\n", encoding="utf-8")
        drift_command = shlex.join((str(base_python), str(drift_stub)))
        drift_env_file = case_root / "matrix-drift.env"
        _write_matrix_environment(drift_env_file, runtime_command=drift_command)
        drift = _json_command(
            "xdsh-doctor version drift",
            [
                str(doctor_exe),
                "--root",
                str(setup_root),
                "--mode",
                "both",
                "--env-file",
                str(drift_env_file),
                "--probe-runtime",
                "--json",
            ],
            environment=runtime_environment,
        )
        if drift.get("overall") not in {"warn", "error"}:
            raise MatrixError("DSH version drift was not surfaced by doctor")
        checks.append("doctor-version-drift")

        cli_environment = dict(runtime_environment)
        cli_environment.update(matrix_values)
        cli_environment.update(
            {
                "XDSH_CLI_ROOT": str(setup_root / "cli"),
                "XDSH_CLI_STATE_ROOT": str(setup_root / "cli" / "state"),
                "XDSH_CLI_WORKSPACE_ROOT": str(setup_root / "cli" / "workspaces"),
                "XDSH_CLI_DSH_HOME": str(setup_root / "cli" / "dsh-home"),
            }
        )
        _run("xdsh --check", [str(cli_exe), "--check"], environment=cli_environment)
        _run("xdsh --version", [str(cli_exe), "--version"], environment=cli_environment)
        _run(
            "xdsh --check plugin command",
            [str(cli_exe), "--check", "--plugin-command", "dsh"],
            environment=cli_environment,
        )
        _run(
            "python -m xdsh --help",
            [str(python), "-m", "xdsh", "--help"],
            environment=cli_environment,
        )
        _run("xdsh-jobs --help", [str(jobs_exe), "--help"], environment=cli_environment)
        _run(
            "xdsh-jobs validate-contract --help",
            [
                str(jobs_exe),
                "--owner-user-id",
                "7",
                "--chat-id",
                "42",
                "validate-contract",
                "--help",
            ],
            environment=cli_environment,
        )
        _run("xdsh-release --help", [str(release_exe), "--help"], environment=cli_environment)
        _run(
            "xdsh-telegram --help",
            [str(telegram_exe), "--help"],
            environment=cli_environment,
        )
        _run(
            "xdsh-channels list",
            [str(channels_exe), "list", "--json"],
            environment=cli_environment,
        )
        _run(
            "xdsh-channel-serve --help",
            [str(channel_serve_exe), "--help"],
            environment=cli_environment,
        )
        if "xdsh-canary" in _optional_entry_point_names(declared_entry_points):
            _run(
                "xdsh-canary --help",
                [str(canary_exe), "--help"],
                environment=cli_environment,
            )
        if "xdsh-config" in _optional_entry_point_names(declared_entry_points):
            settings_path = setup_root / "config" / "settings.json"
            configured = _json_command(
                "xdsh-config show",
                [str(config_exe), "--settings", str(settings_path), "show"],
                environment=cli_environment,
            )
            if configured.get("schema_version") != 1:
                raise MatrixError("xdsh-config returned an invalid settings snapshot")
            _run(
                "xdsh-config validate",
                [str(config_exe), "--settings", str(settings_path), "validate"],
                environment=cli_environment,
            )
        if "xdsh-qq" in _optional_entry_point_names(declared_entry_points):
            _run(
                "xdsh-qq --help",
                [str(qq_exe), "--help"],
                environment=cli_environment,
            )
        checks.append("cli-entry-points")
        _run_plugin_inventory_probe(
            python,
            environment=cli_environment,
            dsh_home=setup_root / "cli" / "dsh-home",
        )
        checks.append("plugin-inventory")
        legacy_paths = (
            setup_root.joinpath(".xclaude"),
            setup_root.joinpath(".dsh"),
        )
        if not any(path.exists() for path in legacy_paths):
            checks.append("isolated-state-root")
        else:
            raise MatrixError("setup created a reserved legacy state path")
        for environment_file in (
            setup_root / "config" / "cli.env",
            setup_root / "config" / "telegram.env",
            setup_root / "config" / "channels.env",
        ):
            if stat.S_IMODE(environment_file.stat().st_mode) & 0o077:
                raise MatrixError("generated environment file is not owner-only")
        if any(path.is_symlink() for path in setup_root.rglob("*")):
            raise MatrixError("setup created a symlink inside the state root")
        checks.append("permissions-and-symlinks")
        return MatrixCase(artifact.name, True, tuple(checks))
    except MatrixError as error:
        return MatrixCase(artifact.name, False, tuple(checks), str(error))


def _artifacts(directory: Path) -> tuple[Path, Path]:
    root = directory.expanduser().resolve()
    wheels = sorted(root.glob("*.whl")) if root.is_dir() else []
    sdists = sorted(root.glob("*.tar.gz")) if root.is_dir() else []
    if len(wheels) != 1 or len(sdists) != 1:
        raise MatrixError(
            f"distribution directory must contain exactly one wheel and sdist "
            f"(found wheel={len(wheels)}, sdist={len(sdists)})"
        )
    return wheels[0], sdists[0]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "distribution",
        type=Path,
        help="directory containing one wheel and one sdist",
    )
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument(
        "--offline",
        action="store_true",
        help="disable index access and build isolation; use only with a complete local cache",
    )
    parser.add_argument(
        "--no-deps",
        action="store_true",
        help="skip project dependency installation (only for artifact/isolation checks)",
    )
    parser.add_argument(
        "--allow-missing-sdk",
        action="store_true",
        help="allow the matrix to continue when --no-deps omits the official SDK",
    )
    parser.add_argument(
        "--dependency-path",
        type=Path,
        action="append",
        default=None,
        help="extra site-packages paths for offline/no-deps artifact checks",
    )
    parser.add_argument(
        "--keep",
        type=Path,
        help="keep temporary case roots under this directory",
    )
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        wheel, sdist = _artifacts(args.distribution)
        base_python = args.python.expanduser().resolve()
        if not base_python.is_file():
            raise MatrixError("base Python executable is missing")
        if args.keep is None:
            temporary = tempfile.TemporaryDirectory(prefix="xdsh-install-matrix-")
            work_root = Path(temporary.name)
        else:
            work_root = args.keep.expanduser().resolve()
            work_root.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary = None
        try:
            cases = tuple(
                _run_case(
                    artifact,
                    base_python=base_python,
                    work_root=work_root,
                    offline=args.offline,
                    no_deps=args.no_deps,
                    allow_missing_sdk=args.allow_missing_sdk,
                    dependency_paths=tuple(args.dependency_path or ()),
                )
                for artifact in (wheel, sdist)
            )
        finally:
            if temporary is not None:
                temporary.cleanup()
    except MatrixError as error:
        payload = {"schema_version": 1, "passed": False, "error": str(error), "cases": []}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        else:
            print(f"public install matrix failed: {error}")
        return 1
    payload = {
        "schema_version": 1,
        "passed": all(case.passed for case in cases),
        "cases": [case.as_dict() for case in cases],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        for case in cases:
            status = "passed" if case.passed else "failed"
            print(f"{case.artifact}: {status} ({', '.join(case.checks) or 'none'})")
            if case.error:
                print(f"- {case.error}")
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
