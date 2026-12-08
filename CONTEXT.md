# XDSH Product Context

XDSH is an independent agent product whose user-facing identity is separate
from the historical service used to establish its migration baseline.

## Language

**XDSH**:
The current product and the only brand presented to users.
_Avoid_: sibling branding, replacement bot, compatibility bot

**Outer Product Capabilities**:
Runner-neutral product behavior such as Telegram, sessions, profiles, memory,
skills, long-task control, and operations.
_Avoid_: legacy-branded shell

**DSH Runtime**:
DeepSeek Harness acting as the inner agent engine behind XDSH.
_Avoid_: XDSH engine, replacement runtime

## Execution rule

Before a task starts, briefly establish its goal, constraints, and acceptance
criteria. For multi-step work, keep the plan concise; then choose and execute
the shortest safe path, batching independent operations where useful. Avoid
speculative detours, unrelated changes, and redundant retries. If blocked,
retain partial progress and report the concrete blocker. This rule is
runner-neutral and never overrides safety, authorization, or resource guards.

**Legacy Parity Source**:
The historical service audited solely to define migration behavior and
isolation boundaries; it is not part of XDSH's user-facing identity.
_Avoid_: XDSH backend, current product shell
