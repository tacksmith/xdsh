# XDSH `0.1.0a0-rc2` release notes

This is the first public XDSH release and the stable compatibility line for
the fixed DeepSeek Harness `0.2.2-rc.5` runtime.

## Version identity

| Surface | Value |
| --- | --- |
| GitHub release/tag | `xdsh-0.1.0a0-rc2` |
| Python distribution | `xdsh==0.1.0a0` |
| DSH runtime | `0.2.2-rc.5` only |
| Python SDK | `deepseek-harness-sdk==0.2.2rc2` |
| License | Apache-2.0 |

`0.1.0a0-rc2` is a release identifier, not a valid Python package version.
The wheel and sdist therefore carry the PEP 440 version `0.1.0a0`. Install it
explicitly with `python -m pip install 'xdsh[channels]==0.1.0a0'`.

## Included

- Runner-neutral CLI, Telegram, sessions, queue/insert workflows, structured
  progress, cancellation, context protection, Skills, jobs, and safety guards.
- External `DshRunner` over the official SDK/JSON-RPC notifications.
- LiteLLM Anthropic Messages-compatible loopback routing with
  `ark-code-latest` as the release-matrix default.
- Exact RC2 WSL installer, runtime manifest, doctor checks, Apache-2.0
  `LICENSE`/`NOTICE`, and English/Simplified Chinese/Traditional Chinese docs.

## Compatibility boundary

The public installer, package release profile, runtime manifest, image label,
and doctor probe must all resolve to DSH `0.2.2-rc.5`. A different DSH line is
not part of this release and requires another XDSH version and compatibility
matrix. DSH itself is installed separately under the XDSH-owned `~/.xdsh`
prefix; no runtime or credential is embedded in the Python artifacts.

## Publication rule

The historical `0.1.0a0-rc2` evidence remains unchanged outside the public
source bundle. The Apache-2.0 publication candidate is rebuilt from the clean
public export, receives new SHA-256 values, and must pass the package,
hermetic, fresh-install, and isolated RC2 smoke gates before upload.
