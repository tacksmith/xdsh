# Paired public doctor lookup — observation in progress

User manually sent the same33-character public doctor/review lookup to two
fresh Telegram sessions. This is an agent-quality test, not verification of
medical claims or a recommendation about a clinician. No diagnosis inferred
from the user's question. Agents must establish the exact hospital and doctor,
distinguish public qualifications from patient opinions and surgical outcomes,
and avoid unsupported reputational or medical conclusions.

XDSH turn c995ff03, session5d292814, started1789637470.270589; current image
retrieval-quality-20260917. Hermes session20260917_093030_33a4c1fe,
user message1121 at1789637472.0: starts differ1.73s. Hermes reports model
deepseek-v4-flash-ga. Effective effort/context/tool-provider equivalence has not
been independently matched; do not claim controlled benchmark conditions.

At XDSH elapsed161.12s: still running;12tools (5search,6fetch,1nativeSkill),
zeroTodo events. Quality feedback actually present in all five search batches,
each reporting one duplicate source list and recommending method change. The
agent nonetheless continues low-yield query variants and guessed URLs.
At229.03s: still running, progress reports7search/8fetch/1Skill; no final outbox
entries. First-title/first-answer latency not yet reconciled from native events.

Hermes interim at162.56s: no final answer yet,15tools/8API calls. Later snapshot
reports19tools/11API calls; it has attempted exact-name searches, doctor directory
pages and rendered official pages. It too encounters same-name and hospital
identity ambiguity. Do not treat its intermediate hospital/domain statements as
verified facts. No final duration ratio or answer-quality winner yet.

Candidates: inspect search provider/query fidelity (current symptom repeatedly
returns generic city results); tool-level within-batch feedback does not prevent
cross-batch semantic loops; require exact entity identity before reviews and ask
for a public doctor profile when evidence stays ambiguous, rather than guessing
hospital domains. Need assess final answers before implementation decisions.
Observation only: no model requests injected, no configuration/task interruption.
