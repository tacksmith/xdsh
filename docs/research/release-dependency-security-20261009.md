# Optional dependency security: 2026-10-09

## Decision and scope

Retain the managed XDSH gateway and LiteLLM's `proxy` extra; upgrade the dependency graph in an isolated build and run the existing real-SDK provider suites plus a fresh dependency audit. This investigation changes documentation only: no installation, live configuration, deployment, service restart, or remote access was performed. It does not change DSH CLI/Web capabilities.

The smallest LiteLLM release fixing the named SSRF advisory is **1.88.6**. The release implementer selected **`litellm[proxy]==1.88.6`** to minimize runtime changes, with explicit patched dependency floors in XDSH wheel metadata. The researcher also evaluated **1.96.2**, another patched release with a higher MCP floor; it was not selected or installed. Both support XDSH's Python 3.10–3.13 matrix by declared metadata. Version 1.88.6 requires `>=3.10,<3.14`; 1.96.2 requires `>=3.10,<3.15`. These declarations establish interpreter eligibility, not passing XDSH integration tests. Sources: [1.88.6 metadata](https://raw.githubusercontent.com/BerriAI/litellm/v1.88.6/pyproject.toml), [1.96.2 metadata](https://raw.githubusercontent.com/BerriAI/litellm/v1.96.2/pyproject.toml).

For cryptography, **50.0.0** is the minimum release covering all four specified findings. Prefer **`cryptography>=50.0.2,<51`** for both independently installable gateway and channel extras: 50.0.2 is the latest stable release observed, published September 30, and updates bundled OpenSSL to 4.0.3. Python 3.10–3.13 are explicitly classified as supported. Sources: [50.0.2 metadata](https://pypi.org/project/cryptography/50.0.2/), [release notes](https://cryptography.io/en/latest/changelog/).

LiteLLM's latest PyPI release observed is **1.104.2**, published October 8, with Python `>=3.10,<3.15`. Latest is recorded for context, not a requirement to expand this fix to a larger feature upgrade. [PyPI release metadata](https://pypi.org/project/litellm/).

## Verified advisories and affected surfaces

| Package / advisory | Confirmed affected surface | Minimum listed fix |
| --- | --- | --- |
| LiteLLM [GHSA-3cv6-jpf6-8222](https://github.com/BerriAI/litellm/security/advisories/GHSA-3cv6-jpf6-8222) | An authenticated **LiteLLM proxy** caller overrides routing/credentials, including nested parameters, causing SSRF and configured-provider-secret exfiltration. | 1.88.6; also 1.89.7, 1.90.7, 1.91.5, 1.92.2, 1.93.2, 1.94.3, 1.95.1, 1.96.2 |
| cryptography [GHSA-g6cj-pr64-35w5](https://github.com/pyca/cryptography/security/advisories/GHSA-g6cj-pr64-35w5) | PKCS#7 **EnvelopedData** decryption APIs expose distinguishable RSA unwrap failures/timing when decrypting untrusted envelopes. Introduced in 44.0.0. | 50.0.0 |
| cryptography [GHSA-jwv3-5hgf-82ww](https://github.com/pyca/cryptography/security/advisories/GHSA-jwv3-5hgf-82ww) | X.509 chain building repeats duplicate self-signed intermediates, amplifying processing time and enabling resource exhaustion. | 49.0.0 |
| cryptography [GHSA-m2h6-j472-rp4c](https://github.com/pyca/cryptography/security/advisories/GHSA-m2h6-j472-rp4c) | X.509 verifier accepts a wildcard SAN broader than a constrained intermediate CA's permitted DNS subtree. | 49.0.0 |
| cryptography [GHSA-537c-gmf6-5ccf](https://github.com/pyca/cryptography/security/advisories/GHSA-537c-gmf6-5ccf) | Vulnerable OpenSSL statically bundled in official pre-fix wheels. Source builds require separately fixing linked OpenSSL. | 48.0.1 |

The LiteLLM maintainer advisory lists backports despite a coarse affected-range header; use the reviewed [GitHub advisory database ranges](https://github.com/advisories/GHSA-3cv6-jpf6-8222) to distinguish patched branch versions. An unconstrained `>=1.88.6` would also permit specifically affected later branch releases, so an exact tested pin is appropriate.

Cryptography's PKCS#7 fix does **not** remove the unauthenticated-content CBC padding-oracle property of EnvelopedData. The maintainer says this is a format property and cannot be fixed in that library. This is a documented limit of the upstream fix, not evidence of a corresponding XDSH exploit. [Maintainer advisory](https://github.com/pyca/cryptography/security/advisories/GHSA-g6cj-pr64-35w5).

## XDSH applicability and the extra boundary

Repository evidence: `src/xdsh/ops/model_gateway.py` imports `litellm` and its SDK HTTP handler, serves HTTP using `ThreadingHTTPServer` bound to `127.0.0.1`, selects an explicitly configured provider route, restricts top-level Messages fields via `_FIELDS`, and supplies provider `model`, `api_base` and `api_key` itself. It does not start LiteLLM's proxy application. This means the SSRF advisory's documented authenticated-proxy endpoint is not directly established as an XDSH endpoint. The advisory also covers nested routing parameters: this narrow source inspection is not proof that all nested SDK behavior is safe. Upgrade and existing routing-policy tests remain necessary.

The `proxy` extra is **not established as unused**. `pyproject.toml` explicitly explains that the pinned native Messages streaming iterator imports proxy auth/types; `docs/research/provider-onboarding-2026-09-07.md` records the actual integration failure and requirement for the complete official extra. Starting a custom HTTP server does not remove this indirect SDK import dependency. Removing the extra without clean-environment native Anthropic streaming verification would risk dropping a supported feature. Preserve the extra for this fix; a later reduction needs upstream import evidence and isolated SDK tests.

For direct cryptography usage, `src/xdsh/channels/feishu.py` uses AES/CBC cipher primitives and `src/xdsh/channels/discord.py` uses Ed25519 verification. Neither inspected implementation invokes PKCS#7 envelope decryption or X.509 path verification. Feishu's PKCS#7 **padding** is not the EnvelopedData API in the oracle advisory. No `pkcs7_decrypt`, `x509.verification`, PyJWT, RestrictedPython, or python-multipart import was found in `src/xdsh` by targeted search. This supports a narrower direct-exposure assessment; it does not audit every dependency's internal code or prove non-exploitability of all deployed configurations.

## Dependency closure and remaining findings

The parent release audit reports the existing full-extra environment includes MCP 1.26, Starlette 0.50, PyJWT 2.12, python-multipart 0.0.27 and RestrictedPython 8.1. This note treats those installed versions as provided audit evidence, not an independently reconstructed lockfile.

LiteLLM 1.96.2's published source declares compatible ranges including `mcp>=1.28.1,<2`, `starlette>=1.0.1,<2`, `PyJWT>=2.13,<3`, `python-multipart>=0.0.27,<1`, and `RestrictedPython>=8.1,<9`. These ranges permit fresher patched versions but their floors do not exclude every reported vulnerability. Its `cryptography>=49,<51` extra floor is too low for the PKCS#7 finding; the upstream `tool.uv` override to `>=50` does not become a dependency constraint of XDSH consumers. Put XDSH's cryptography floor in the gateway extra as well as channels so gateway-only installation is covered. [Upstream project metadata](https://raw.githubusercontent.com/BerriAI/litellm/v1.96.2/pyproject.toml).

| Closure finding | Affected operation / scope | Required evidence or floor |
| --- | --- | --- |
| python-multipart [GHSA-6jv3-5f52-599m](https://github.com/Kludex/python-multipart/security/advisories/GHSA-6jv3-5f52-599m) | Semicolon-separated URL-encoded form fields can differ from an intermediary's parsing. | >=0.0.30 |
| python-multipart [GHSA-5rvq-cxj2-64vf](https://github.com/Kludex/python-multipart/security/advisories/GHSA-5rvq-cxj2-64vf) | Quadratic querystring parsing with semicolon separators. | >=0.0.30 |
| python-multipart [GHSA-v9pg-7xvm-68hf](https://github.com/Kludex/python-multipart/security/advisories/GHSA-v9pg-7xvm-68hf) | Negative Content-Length supplied directly to `parse_form` can buffer an entire body. The maintainer explicitly excludes Starlette/FastAPI, which use a different parser API. | >=0.0.31 |
| RestrictedPython [GHSA-ffg3-p8fm-mjx2](https://github.com/zopefoundation/RestrictedPython/security/advisories/GHSA-ffg3-p8fm-mjx2) | Positional-only parameters shadow restricted guard hooks. | >=8.3 |
| RestrictedPython [GHSA-hp3v-5vw7-fx9w](https://github.com/zopefoundation/RestrictedPython/security/advisories/GHSA-hp3v-5vw7-fx9w) | `string.Formatter` field resolution bypasses guard policy. | >=8.4 |
| PyJWT [GHSA-gvp8-978c-rx2q](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-gvp8-978c-rx2q) | Reusing one mutable decode-options mapping after an unverified decode can silently retain disabled claim checks. Signature verification is unaffected. | Advisory still lists **no patched version**; affected range is >=2.11.0,<=2.13.0. |

Do not claim that choosing a version outside the PyJWT advisory's recorded range is proof of a released fix. Its maintainer update describes a prepared copy-before-mutation fix pending release planning. Confirm current release code or release notes and retain the documented limitation if the database still lacks a fix. XDSH's inspected managed gateway has no direct JWT decode path, and imports of proxy types do not establish that a proxy JWT endpoint is running. [Maintainer advisory](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-gvp8-978c-rx2q).

An isolated latest-compatible resolution can fix the closure without replacing LiteLLM's official extra. For reproducible protection against minimum-version or already-installed vulnerable resolution, use release constraints/locks or explicit floors matching verified patched versions; confirm the resulting full graph with pip-audit. Neither a version bump alone nor disabling unused proxy endpoints is evidence of an audit-clean graph.

## Compatibility and release validation limits

Cryptography 49 removes **Intel macOS support and published x86_64 macOS wheels**, not just an optional optimization. Versions 50.x support the declared Python matrix on supported platforms but cannot preserve upstream Intel macOS support by metadata changes. Record this boundary; do not silently fall back to vulnerable 46.x. [Upstream release notes](https://cryptography.io/en/latest/changelog/#v49-0-0).

The release implementer should verify clean installs for Python 3.10–3.13 where available, run the real-SDK Anthropic/OpenAI/Azure/Gemini streaming and cancellation suites, exercise channel AES/Ed25519 fixtures, and rerun full-extra pip-audit. This researcher did not execute those tests or validate a new installed graph. No clean-audit or deployment claim is made here.

## Implementer closure (after the research handoff)

The implementer retained patched LiteLLM **1.88.6**, added the security floors to
consumer metadata for independently installable extras, and regenerated the lock.
The complete Mac all-extra/development graph and actual Linux Python 3.10/3.13
graphs passed pip-audit on October 9. This is a dated database result, not an
independent human security audit or proof of no undisclosed vulnerabilities.
The unpublished XDSH distribution is not in the advisory database; that skip is
explicitly retained, not silently counted as an audited third-party package.

The residual PyJWT question was checked against installed **2.15.1** source:
`PyJWT._merge_options` copies the caller mapping before setting defaults. A
credential-free probe decoded a synthetic expired token without signature
verification, confirmed the supplied options mapping stayed unchanged, then
reenabled signature verification with the same mapping and confirmed expiration
was rejected. This verifies the reported mutation pattern in the selected build;
it does not invent an official fixed-version entry for an advisory that lacks one.

Newly discovered remaining findings in multidict, oauthlib, urllib3 and the pytest
test tool were resolved to 6.9.1, 4.0.0, 2.8.0 and 9.0.3 respectively. Pytest-asyncio
1.3.0 supports pytest 9 and Python 3.10. The resulting full suite passed 2,452
tests; new SDK/provider/channel tests remained green and the freshly installed
candidate plus isolated LiteLLM 1.88.6 gateway passed all four real DSH smoke cases.
No live gateway, Bot or remote host was altered. The final evidence and limits are
recorded in [release closeout](release-closeout-20261009.md).
