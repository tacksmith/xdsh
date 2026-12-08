"""Run an isolated, auditable XDSH Telegram canary.

The canary controller is deliberately narrower than the production launcher:
it can start, inspect, stop, and roll back only a container carrying the
``telegram-canary`` label.  It never replaces ``xdsh-telegram`` and never
opens or sources an environment file.  Docker receives the explicitly chosen
independent environment file, while manifests contain only names, hashes,
statuses, and timestamps.

This is an operational safety seam for developer-preview DSH images.  A
canary must use a separate Telegram bot; sharing the production bot would
make two polling consumers race and is rejected by the path policy.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from xdsh.core.product_control import safe_exception_text
from xdsh.version import XDSH_VERSION, XDSH_VERSION_DISPLAY

CanaryStatus = Literal[
    "planned",
    "running",
    "stopped",
    "failed",
    "unknown",
    "rollback_requested",
    "rollback_failed",
    "rolled_back",
]

_CANARY_ROLE = "telegram-canary"
_DEFAULT_PROXY_URL = "http://127.0.0.1:7895"
_DEFAULT_DSH_VERSION = "0.2.2-rc.5"
_IMAGE_TAG = re.compile(r"^xdsh-telegram:(?P<tag>[A-Za-z0-9][A-Za-z0-9._-]{0,100})$")
_IMAGE_DIGEST = re.compile(r"^xdsh-telegram@sha256:[0-9a-f]{64}$")
_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_ENV_NAME = re.compile(r"^telegram-canary-[A-Za-z0-9._-]{1,48}\.env$")
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+\-]{0,199}$")
_DSH_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-(?:rc|alpha|beta)\.[0-9]+)?$")
_IMAGE_ID = re.compile(r"^sha256:[0-9a-f]{64}$")
_MAX_DOCKER_OUTPUT = 8_192
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


class CanaryError(ValueError):
    """A canary request or lifecycle failed a safety check."""


@dataclass(frozen=True, slots=True)
class DockerResult:
    """Bounded result returned by one Docker CLI invocation."""

    returncode: int
    stdout: str = ""
    stderr: str = ""


DockerCall = Callable[[Sequence[str], float, bool], DockerResult]


@dataclass(frozen=True, slots=True)
class ImageInfo:
    """Identity of an already-present candidate image."""

    image_id: str
    configured_user: str
    dsh_runtime_version: str
    repo_digests: tuple[str, ...] = ()

    @property
    def primary_digest(self) -> str | None:
        return self.repo_digests[0] if self.repo_digests else None


@dataclass(frozen=True, slots=True)
class CanaryRequest:
    """Validated inputs for a new side-by-side canary container."""

    root: Path
    image: str
    env_file: Path
    run_id: str
    proxy_url: str = _DEFAULT_PROXY_URL
    model: str | None = None
    expected_dsh_version: str = _DEFAULT_DSH_VERSION
    uid: int = field(default_factory=os.getuid)
    gid: int = field(default_factory=os.getgid)
    # Tests may provide a temporary home.  The CLI leaves this unset, which
    # enforces the real operator boundary ``~/.xdsh``.
    home: Path | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        root = validate_xdsh_root(self.root, home=self.home)
        env_file = validate_canary_env_file(self.env_file, root=root)
        image = validate_candidate_image(self.image)
        run_id = validate_run_id(self.run_id)
        proxy_url = validate_loopback_url(self.proxy_url)
        expected_dsh_version = validate_dsh_version(self.expected_dsh_version)
        if self.model is not None:
            validate_model(self.model)
        if self.uid < 0 or self.gid < 0:
            raise CanaryError("canary UID/GID must be non-negative")
        object.__setattr__(self, "root", root)
        object.__setattr__(self, "env_file", env_file)
        object.__setattr__(self, "image", image)
        object.__setattr__(self, "run_id", run_id)
        object.__setattr__(self, "proxy_url", proxy_url)
        object.__setattr__(self, "expected_dsh_version", expected_dsh_version)
        if self.model is not None:
            object.__setattr__(self, "model", self.model.strip())

    @property
    def run_root(self) -> Path:
        return self.root / "canary" / self.run_id

    @property
    def state_root(self) -> Path:
        return self.run_root / "state"

    @property
    def workspace_root(self) -> Path:
        return self.run_root / "workspaces"

    @property
    def manifest_path(self) -> Path:
        return self.run_root / "manifest.json"

    @property
    def container_name(self) -> str:
        return f"xdsh-telegram-canary-{self.run_id}"


@dataclass(frozen=True, slots=True)
class CanaryTarget:
    """A validated existing canary selected for inspection or recovery."""

    root: Path
    run_id: str
    home: Path | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        root = validate_xdsh_root(self.root, home=self.home)
        run_id = validate_run_id(self.run_id)
        object.__setattr__(self, "root", root)
        object.__setattr__(self, "run_id", run_id)

    @property
    def run_root(self) -> Path:
        return self.root / "canary" / self.run_id

    @property
    def manifest_path(self) -> Path:
        return self.run_root / "manifest.json"

    @property
    def container_name(self) -> str:
        return f"xdsh-telegram-canary-{self.run_id}"


def validate_run_id(value: str) -> str:
    """Validate a run identifier used in both paths and a Docker name."""

    if _RUN_ID.fullmatch(value) is None or value in {".", ".."}:
        raise CanaryError("run ID must be 1-32 safe characters")
    return value


def validate_candidate_image(value: str) -> str:
    """Accept only an explicitly tagged, non-production candidate image."""

    if _IMAGE_DIGEST.fullmatch(value):
        return value
    match = _IMAGE_TAG.fullmatch(value)
    if match is None:
        raise CanaryError("candidate image must be xdsh-telegram:<tag> or a sha256 digest")
    tag = match.group("tag").casefold()
    if tag in {"latest", "0.1.0a0", XDSH_VERSION, XDSH_VERSION_DISPLAY}:
        raise CanaryError("production/latest image tags cannot be used for a canary")
    if not any(marker in tag for marker in ("alpha", "candidate", "compat", "canary")):
        raise CanaryError("candidate image tag must identify a preview/candidate build")
    return value


def validate_xdsh_root(raw: Path, *, home: Path | None = None) -> Path:
    """Resolve a root and keep it below the operator's dedicated ``.xdsh``."""

    expanded = raw.expanduser()
    if _contains_symlink(expanded):
        raise CanaryError("XDSH root or one of its parents is a symlink")
    resolved = expanded.resolve(strict=False)
    if any(part.casefold() in {".xclaude", ".dsh"} for part in resolved.parts):
        raise CanaryError("XDSH root must not overlap a reserved runtime root")
    home_root = (home or Path.home()).expanduser().resolve(strict=True)
    xdsh_root = home_root / ".xdsh"
    if resolved == Path(resolved.anchor) or not resolved.is_relative_to(xdsh_root):
        raise CanaryError("canary root must stay below ~/.xdsh")
    if resolved.exists():
        stat_result = resolved.stat()
        if not resolved.is_dir():
            raise CanaryError("canary root is not a directory")
        if stat_result.st_uid != os.getuid():
            raise CanaryError("canary root is not owned by the current user")
        if stat_result.st_mode & 0o077:
            raise CanaryError("canary root must not be group/world accessible")
    return resolved


def validate_canary_env_file(raw: Path, *, root: Path) -> Path:
    """Require a separate owner-only bot file without reading its contents."""

    path = raw.expanduser()
    if _contains_symlink(path):
        raise CanaryError("canary environment file or its parents is a symlink")
    resolved = path.resolve(strict=False)
    config_root = (root / "config").resolve(strict=False)
    if not config_root.is_dir() or _contains_symlink(config_root):
        raise CanaryError("XDSH config directory is missing or unsafe")
    config_stat = config_root.stat()
    if config_stat.st_uid != os.getuid() or (config_stat.st_mode & 0o077):
        raise CanaryError("XDSH config directory must be current-user owned and private")
    if not resolved.is_relative_to(config_root) or len(
        resolved.relative_to(config_root).parts
    ) != 1:
        raise CanaryError("canary environment file must be a direct child of ~/.xdsh/config")
    if _ENV_NAME.fullmatch(resolved.name) is None:
        raise CanaryError(
            "canary environment file must be named telegram-canary-<id>.env; "
            "the production telegram.env is rejected"
        )
    if not resolved.is_file():
        raise CanaryError("canary environment file is not a regular file")
    stat_result = resolved.stat()
    if stat_result.st_uid != os.getuid() or (stat_result.st_mode & 0o777) != 0o600:
        raise CanaryError("canary environment file must be current-user owned with mode 0600")
    if stat_result.st_nlink != 1:
        raise CanaryError("canary environment file must not have hard links")
    return resolved


def validate_loopback_url(value: str) -> str:
    """Validate an HTTP(S) endpoint whose host is loopback only."""

    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in _LOOPBACK_HOSTS:
        raise CanaryError("canary proxy URL must use an HTTP(S) loopback host")
    if parsed.username is not None or parsed.password is not None:
        raise CanaryError("canary proxy URL must not contain credentials")
    if parsed.query or parsed.fragment:
        raise CanaryError("canary proxy URL must not contain query or fragment data")
    try:
        port = parsed.port
    except ValueError as error:
        raise CanaryError("canary proxy URL has an invalid port") from error
    if port is not None and not 1 <= port <= 65_535:
        raise CanaryError("canary proxy URL port is outside the valid range")
    return value


def validate_model(value: str) -> str:
    """Validate an optional model override without contacting a provider."""

    if _MODEL_ID.fullmatch(value.strip()) is None:
        raise CanaryError("model ID contains unsafe characters")
    return value.strip()


def validate_dsh_version(value: str) -> str:
    """Validate the expected official DSH runtime version label."""

    normalized = value.strip()
    if _DSH_VERSION.fullmatch(normalized) is None:
        raise CanaryError("DSH runtime version is not a supported version string")
    return normalized


def parse_image_inspect(
    output: str,
    *,
    expected_user: str,
    expected_dsh_version: str,
) -> ImageInfo:
    """Parse the narrow, content-free format requested from Docker."""

    if len(output) > _MAX_DOCKER_OUTPUT:
        raise CanaryError("Docker image metadata exceeded the bounded output limit")
    lines = output.strip("\r\n").splitlines()
    if len(lines) != 1:
        raise CanaryError("Docker image metadata has an unexpected shape")
    fields = lines[0].split("\t")
    if len(fields) != 4:
        raise CanaryError("Docker image metadata is incomplete")
    image_id, configured_user, raw_digests, dsh_runtime_version = fields
    if _IMAGE_ID.fullmatch(image_id) is None:
        raise CanaryError("Docker did not return a full immutable image ID")
    if configured_user != expected_user:
        raise CanaryError("candidate image user does not match the deployment account")
    if dsh_runtime_version != validate_dsh_version(expected_dsh_version):
        raise CanaryError(
            "candidate image DSH runtime version does not match the requested profile"
        )
    digests = tuple(item for item in raw_digests.split(",") if item)
    if any(not re.fullmatch(r"xdsh-telegram@sha256:[0-9a-f]{64}", item) for item in digests):
        raise CanaryError("Docker returned an invalid repository digest")
    return ImageInfo(
        image_id=image_id,
        configured_user=configured_user,
        dsh_runtime_version=dsh_runtime_version,
        repo_digests=digests,
    )


def build_docker_run_command(request: CanaryRequest, image: ImageInfo) -> tuple[str, ...]:
    """Build the fixed, non-root Docker argv for a canary start."""

    uid_gid = f"{request.uid}:{request.gid}"
    command: list[str] = [
        "docker",
        "run",
        "--detach",
        "--pull=never",
        "--name",
        request.container_name,
        "--hostname",
        request.container_name,
        "--label",
        f"com.xdsh.role={_CANARY_ROLE}",
        "--label",
        f"com.xdsh.canary.run-id={request.run_id}",
        "--label",
        f"com.xdsh.canary.image-id={image.image_id}",
        "--label",
        f"com.xdsh.canary.dsh-version={image.dsh_runtime_version}",
        "--restart",
        "no",
        "--stop-timeout",
        "30",
        "--init",
        "--user",
        uid_gid,
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges=true",
        "--pids-limit",
        "256",
        "--memory",
        "4g",
        "--cpus",
        "4",
        "--network",
        "host",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=256m,mode=1777",
        "--mount",
        f"type=bind,src={request.state_root},dst=/state",
        "--mount",
        f"type=bind,src={request.workspace_root},dst=/workspace",
        "--env-file",
        str(request.env_file),
        "--env",
        "XDSH_STATE_ROOT=/state",
        "--env",
        "XDSH_WORKSPACE_ROOT=/workspace",
        "--env",
        "XDSH_DSH_HOME=/state/dsh-home",
        "--env",
        f"XDSH_TELEGRAM_PROXY_URL={request.proxy_url}",
        "--env",
        f"XDSH_CANARY_RUN_ID={request.run_id}",
    ]
    if request.model is not None:
        command.extend(("--env", f"XDSH_LITELLM_MODEL={request.model}"))
    command.append(request.image)
    return tuple(command)


def _contains_symlink(path: Path) -> bool:
    """Check existing path components without following a symlink."""

    absolute = path if path.is_absolute() else Path.cwd() / path
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current /= part
        if current.is_symlink():
            return True
    return False


def _ensure_private_dir(path: Path) -> None:
    if path.is_symlink():
        raise CanaryError(f"refusing symlink directory: {path.name}")
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    path.chmod(0o700)


def _prepare_request_dirs(request: CanaryRequest) -> None:
    root = request.root
    if not root.exists():
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        root.chmod(0o700)
    canary_root = root / "canary"
    if canary_root.exists():
        if canary_root.is_symlink() or not canary_root.is_dir():
            raise CanaryError("XDSH canary root is not a private directory")
        if canary_root.stat().st_uid != os.getuid():
            raise CanaryError("XDSH canary root is not owned by the current user")
        canary_root.chmod(0o700)
    else:
        canary_root.mkdir(mode=0o700)
    if request.run_root.exists() or request.run_root.is_symlink():
        raise CanaryError("canary run root already exists; choose a fresh run ID")
    _ensure_private_dir(request.run_root)
    _ensure_private_dir(request.state_root)
    _ensure_private_dir(request.workspace_root)


def _timestamp(clock: Callable[[], float]) -> str:
    return datetime.fromtimestamp(clock(), tz=timezone.utc).isoformat()


def _initial_manifest(
    request: CanaryRequest,
    image: ImageInfo,
    *,
    clock: Callable[[], float],
) -> dict[str, object]:
    now = _timestamp(clock)
    return {
        "schema_version": 1,
        "role": _CANARY_ROLE,
        "status": "planned",
        "run_id": request.run_id,
        "container": request.container_name,
        "image": request.image,
        "image_id": image.image_id,
        "image_digest": image.primary_digest,
        "dsh_runtime_version": image.dsh_runtime_version,
        "configured_user": image.configured_user,
        "env_file": request.env_file.relative_to(request.root).as_posix(),
        "state_dir": request.state_root.relative_to(request.root).as_posix(),
        "workspace_dir": request.workspace_root.relative_to(request.root).as_posix(),
        "network": "host (no published ports; loopback provider expected)",
        "created_at": now,
        "updated_at": now,
        "transitions": [{"status": "planned", "at": now}],
    }


def _write_json(path: Path, payload: dict[str, object]) -> None:
    """Atomically write a mode-0600 manifest below a validated run root."""

    if path.is_symlink() or _contains_symlink(path.parent):
        raise CanaryError("refusing a symlink manifest")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".manifest-",
        suffix=".tmp",
        dir=path.parent,
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        path.chmod(0o600)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _read_manifest(target: CanaryTarget) -> dict[str, object]:
    if _contains_symlink(target.run_root):
        raise CanaryError("canary run root or one of its parents is a symlink")
    path = target.manifest_path
    if path.is_symlink() or not path.is_file():
        raise CanaryError("canary manifest is missing or unsafe")
    stat_result = path.stat()
    if stat_result.st_uid != os.getuid() or (stat_result.st_mode & 0o777) != 0o600:
        raise CanaryError("canary manifest must be current-user owned with mode 0600")
    if stat_result.st_size > 64 * 1024:
        raise CanaryError("canary manifest exceeds the bounded size")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise CanaryError(f"canary manifest is unreadable: {type(error).__name__}") from error
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise CanaryError("canary manifest has an unsupported schema")
    if payload.get("role") != _CANARY_ROLE:
        raise CanaryError("selected manifest is not a Telegram canary")
    if payload.get("run_id") != target.run_id or payload.get("container") != target.container_name:
        raise CanaryError("canary manifest identity does not match the requested run")
    image = payload.get("image")
    if not isinstance(image, str):
        raise CanaryError("canary manifest has no image identity")
    validate_candidate_image(image)
    return payload


def _transition(
    path: Path,
    status: CanaryStatus,
    *,
    clock: Callable[[], float],
    home: Path | None = None,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    target_root = path.parent.parent.parent
    target = CanaryTarget(target_root, path.parent.name, home=home)
    payload = _read_manifest(target)
    now = _timestamp(clock)
    payload["status"] = status
    payload["updated_at"] = now
    transitions = payload.get("transitions")
    if not isinstance(transitions, list):
        transitions = []
    transitions.append({"status": status, "at": now})
    payload["transitions"] = transitions[-32:]
    if extra:
        payload.update(extra)
    _write_json(path, payload)
    return payload


_IMAGE_FORMAT = (
    "{{.Id}}\t{{.Config.User}}\t{{join .RepoDigests \",\"}}\t"
    '{{index .Config.Labels "com.xdsh.dsh-runtime-version"}}'
)
_CONTAINER_FORMAT = (
    '{{index .Config.Labels "com.xdsh.role"}}\t'
    '{{index .Config.Labels "com.xdsh.canary.run-id"}}\t'
    "{{.State.Status}}\t{{.Image}}"
)


def _default_docker(args: Sequence[str], timeout: float, check: bool = True) -> DockerResult:
    try:
        completed = subprocess.run(
            ["docker", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise CanaryError(f"Docker invocation failed: {type(error).__name__}") from error
    result = DockerResult(completed.returncode, completed.stdout, completed.stderr)
    if len(result.stdout) > _MAX_DOCKER_OUTPUT or len(result.stderr) > _MAX_DOCKER_OUTPUT:
        raise CanaryError("Docker output exceeded the bounded limit")
    if check and result.returncode != 0:
        detail = _safe_docker_text(result.stderr or result.stdout)
        raise CanaryError(f"Docker command failed: {detail or 'unknown error'}")
    return result


def _safe_docker_text(value: str) -> str:
    """Keep Docker errors bounded and avoid echoing credential-like values."""

    text = re.sub(r"(?i)(?:bearer\s+|sk-|key-|token-)[A-Za-z0-9._~+/=-]{8,}", "***", value)
    text = re.sub(r"https?://[^/@\s:]+:[^/@\s]+@", "https://***:***@", text)
    return text.replace("\n", " ").replace("\r", " ").strip()[:400]


class CanaryController:
    """Perform lifecycle operations through a narrow Docker command seam."""

    def __init__(
        self,
        *,
        docker: DockerCall = _default_docker,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._docker = docker
        self._clock = clock

    def inspect_image(self, request: CanaryRequest) -> ImageInfo:
        expected_user = f"{request.uid}:{request.gid}"
        result = self._docker(
            ("image", "inspect", "--format", _IMAGE_FORMAT, request.image),
            15.0,
            True,
        )
        return parse_image_inspect(
            result.stdout,
            expected_user=expected_user,
            expected_dsh_version=request.expected_dsh_version,
        )

    def start(self, request: CanaryRequest, *, confirm: bool = False) -> dict[str, object]:
        if not confirm:
            raise CanaryError("starting a canary requires --confirm-canary")
        _prepare_request_dirs(request)
        if self._container_exists(request.container_name):
            raise CanaryError(
                f"a container with this canary name already exists: {request.container_name}"
            )
        image = self.inspect_image(request)
        manifest = _initial_manifest(request, image, clock=self._clock)
        _write_json(request.manifest_path, manifest)
        try:
            self._docker(build_docker_run_command(request, image)[1:], 45.0, True)
            self._verify_container(
                request.container_name,
                request.run_id,
                image.image_id,
            )
        except CanaryError as error:
            _transition(
                request.manifest_path,
                "failed",
                clock=self._clock,
                home=request.home,
                extra={"failure_category": type(error).__name__},
            )
            raise
        return _transition(
            request.manifest_path,
            "running",
            clock=self._clock,
            home=request.home,
        )

    def plan(self, request: CanaryRequest) -> dict[str, object]:
        """Inspect the image and return a redacted, non-mutating launch plan."""

        image = self.inspect_image(request)
        return {
            "schema_version": 1,
            "role": _CANARY_ROLE,
            "container": request.container_name,
            "image": request.image,
            "image_id": image.image_id,
            "image_digest": image.primary_digest,
            "dsh_runtime_version": image.dsh_runtime_version,
            "env_file": request.env_file.relative_to(request.root).as_posix(),
            "state_dir": request.state_root.relative_to(request.root).as_posix(),
            "workspace_dir": request.workspace_root.relative_to(request.root).as_posix(),
            "argv": list(build_docker_run_command(request, image)),
            "mutates": False,
        }

    def status(self, target: CanaryTarget) -> dict[str, object]:
        manifest = _read_manifest(target)
        result = self._docker(
            ("container", "inspect", "--format", _CONTAINER_FORMAT, target.container_name),
            10.0,
            False,
        )
        if result.returncode == 1:
            return {**manifest, "container_status": "missing"}
        if result.returncode != 0:
            raise CanaryError("Docker could not inspect the canary")
        role, run_id, state, image_id = _parse_container_metadata(result.stdout)
        if role != _CANARY_ROLE or run_id != target.run_id:
            raise CanaryError("container labels do not match the canary manifest")
        expected_image = manifest.get("image_id")
        if expected_image != image_id:
            raise CanaryError("container image identity differs from the canary manifest")
        return {**manifest, "container_status": state}

    def stop(self, target: CanaryTarget, *, confirm: bool = False) -> dict[str, object]:
        if not confirm:
            raise CanaryError("stopping a canary requires --confirm-canary")
        manifest = _read_manifest(target)
        result = self._docker(
            ("container", "inspect", "--format", _CONTAINER_FORMAT, target.container_name),
            10.0,
            False,
        )
        if result.returncode == 1:
            return _transition(
                target.manifest_path,
                "unknown",
                clock=self._clock,
                home=target.home,
                extra={"container_status": "missing"},
            )
        if result.returncode != 0:
            raise CanaryError("Docker could not inspect the canary before stopping")
        role, run_id, state, image_id = _parse_container_metadata(result.stdout)
        if (
            role != _CANARY_ROLE
            or run_id != target.run_id
            or image_id != _manifest_image_id(manifest)
        ):
            raise CanaryError("stop target identity differs from the canary manifest")
        if state not in {"exited", "created", "dead"}:
            self._docker(("stop", "--time", "30", target.container_name), 45.0, True)
        return _transition(
            target.manifest_path,
            "stopped",
            clock=self._clock,
            home=target.home,
        )

    def rollback(self, target: CanaryTarget, *, confirm: bool = False) -> dict[str, object]:
        if not confirm:
            raise CanaryError("rollback requires --confirm-canary")
        manifest = _read_manifest(target)
        _transition(
            target.manifest_path,
            "rollback_requested",
            clock=self._clock,
            home=target.home,
        )
        try:
            result = self._docker(
                ("container", "inspect", "--format", _CONTAINER_FORMAT, target.container_name),
                10.0,
                False,
            )
            if result.returncode == 0:
                role, run_id, state, image_id = _parse_container_metadata(result.stdout)
                if role != _CANARY_ROLE or run_id != target.run_id:
                    raise CanaryError("rollback target is not an XDSH canary")
                if image_id != _manifest_image_id(manifest):
                    raise CanaryError("rollback target image differs from the manifest")
                if state not in {"exited", "created", "dead"}:
                    self._docker(("stop", "--time", "30", target.container_name), 45.0, True)
                self._docker(("container", "rm", "--force", target.container_name), 30.0, True)
            elif result.returncode == 1:
                raise CanaryError(
                    "rollback target is missing; refusing to claim a verified rollback"
                )
            else:
                raise CanaryError("Docker could not inspect the rollback target")
        except CanaryError as error:
            _transition(
                target.manifest_path,
                "rollback_failed",
                clock=self._clock,
                home=target.home,
                extra={"failure_category": type(error).__name__},
            )
            raise
        return _transition(
            target.manifest_path,
            "rolled_back",
            clock=self._clock,
            home=target.home,
        )

    def _container_exists(self, name: str) -> bool:
        # Never request the default full inspect payload: it includes the
        # container environment and could expose Telegram/provider secrets.
        result = self._docker(
            ("container", "inspect", "--format", "{{.Id}}", name),
            10.0,
            False,
        )
        if result.returncode == 0:
            return True
        if result.returncode == 1:
            return False
        raise CanaryError("Docker could not inspect the requested container name")

    def _verify_container(self, name: str, run_id: str, image_id: str) -> None:
        result = self._docker(
            ("container", "inspect", "--format", _CONTAINER_FORMAT, name),
            10.0,
            False,
        )
        if result.returncode != 0:
            raise CanaryError("candidate container did not become inspectable")
        role, observed_run_id, _state, observed_image_id = _parse_container_metadata(result.stdout)
        if role != _CANARY_ROLE or observed_run_id != run_id:
            raise CanaryError("candidate container labels failed the canary identity check")
        if observed_image_id != image_id:
            raise CanaryError("candidate container image identity check failed")


def _manifest_image_id(payload: dict[str, object]) -> str:
    value = payload.get("image_id")
    if not isinstance(value, str) or _IMAGE_ID.fullmatch(value) is None:
        raise CanaryError("canary manifest has an invalid image ID")
    return value


def _parse_container_metadata(output: str) -> tuple[str, str, str, str]:
    if len(output) > _MAX_DOCKER_OUTPUT:
        raise CanaryError("Docker container metadata exceeded the bounded output limit")
    lines = output.strip("\r\n").splitlines()
    if len(lines) != 1:
        raise CanaryError("Docker container metadata has an unexpected shape")
    fields = lines[0].split("\t")
    if len(fields) != 4 or any(not field for field in fields):
        raise CanaryError("Docker container metadata is incomplete")
    role, run_id, state, image_id = fields
    validate_run_id(run_id)
    if _IMAGE_ID.fullmatch(image_id) is None:
        raise CanaryError("Docker container metadata has an invalid image ID")
    return role, run_id, state, image_id


def _target_from_args(root: Path, run_id: str) -> CanaryTarget:
    return CanaryTarget(root=root, run_id=run_id)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("~/.xdsh"))
    parser.add_argument("--json", action="store_true", help="emit a machine-readable manifest")
    subparsers = parser.add_subparsers(dest="command", required=True)

    start = subparsers.add_parser("start", help="start a side-by-side canary")
    start.add_argument("--image", required=True)
    start.add_argument("--env-file", type=Path, required=True)
    start.add_argument("--run-id", required=True)
    start.add_argument("--proxy-url", default=_DEFAULT_PROXY_URL)
    start.add_argument("--model")
    start.add_argument("--dsh-version", default=_DEFAULT_DSH_VERSION)
    start.add_argument(
        "--confirm-canary",
        action="store_true",
        help="confirm that the independent bot may start polling",
    )

    plan = subparsers.add_parser("plan", help="inspect an image and print a non-mutating plan")
    plan.add_argument("--image", required=True)
    plan.add_argument("--env-file", type=Path, required=True)
    plan.add_argument("--run-id", required=True)
    plan.add_argument("--proxy-url", default=_DEFAULT_PROXY_URL)
    plan.add_argument("--model")
    plan.add_argument("--dsh-version", default=_DEFAULT_DSH_VERSION)

    for name, help_text in (
        ("status", "inspect a canary without changing it"),
        ("stop", "stop a canary and retain its container for inspection"),
        ("rollback", "stop and remove only the selected canary container"),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("--run-id", required=True)
        if name != "status":
            command.add_argument("--confirm-canary", action="store_true")
    return parser


def _print_result(result: dict[str, object], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return
    status = result.get("status", result.get("container_status", "planned"))
    print(f"XDSH canary {status}: {result.get('run_id', result.get('container', 'unknown'))}")
    if result.get("container_status"):
        print(f"container={result['container_status']}")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command in {"start", "plan"}:
            request = CanaryRequest(
                root=args.root,
                image=args.image,
                env_file=args.env_file,
                run_id=args.run_id,
                proxy_url=args.proxy_url,
                model=args.model,
                expected_dsh_version=args.dsh_version,
            )
            controller = CanaryController()
            if args.command == "start":
                result = controller.start(request, confirm=args.confirm_canary)
            else:
                result = controller.plan(request)
        else:
            target = _target_from_args(args.root, args.run_id)
            controller = CanaryController()
            if args.command == "status":
                result = controller.status(target)
            elif args.command == "stop":
                result = controller.stop(target, confirm=args.confirm_canary)
            else:
                result = controller.rollback(target, confirm=args.confirm_canary)
    except (CanaryError, OSError) as error:
        raise SystemExit(safe_exception_text(error, max_chars=600)) from None
    _print_result(result, as_json=args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
