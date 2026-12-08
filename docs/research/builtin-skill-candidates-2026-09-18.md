# Assessment: learned Skills suitable for the XDSH bundle

The assessment resulted in two bundled Skills: the unified verifier is enabled;
workspace cleanup is bundled but disabled by default. Existing user-owned Skills
on Ubuntu1080 were not overwritten or deleted.
Read the14local bundled Skill bodies and12workspace Skill bodies under
/workspace/.xdsh/skills on authorized Ubuntu1080. File metadata says
x-xdsh-owner:agent-approved; independent authorship/license and approval hashes
were not audited in this pass. Inclusion in a public release needs that audit.

## Recommended consolidation

| Observed project Skills | Recommendation | Proposed home |
| --- | --- | --- |
| verify-model-availability; verify-model-plan-availability | High priority after correction; merge overlapping workflows | One optional built-in model/plan availability Skill |
| npm-package-release-verification; python-release-research | High priority; generic version/channel/change/platform verification with provider-specific references | One built-in software-release verification Skill |
| evidence-verification-unified; web-scraping-js-rendered-china | Unified verifier is now the single bundled entry; JS fetching remains an on-demand safe-access reference | `src/xdsh/skills/evidence-verification-unified` |
| city-transit-rule-verification; transit-effective-time-verification | Merge and generalize jurisdiction, effective version, supersession and exact clauses | Optional current-policy verification module |
| session-workspace-cleanup | Bundled, default disabled; its path/active-job/confirmation rules were rewritten | `src/xdsh/skills/session-workspace-cleanup` |
| doctor-comparison-by-evidence; doctor-reputation-verification | Not safe to bundle as written; optional specialized module only after rewrite | Doctor identity and public-evidence verification, not clinical ranking |
| openai-grant-application-research | Too vendor-specific for default core; preserve as optional reference/example | Optional funding-program research pack |

## Blocking defects in current text

1. verify-model-plan-availability requires four independently collected evidence
   classes and a checklist of at least three, even when one decisive applicable
   source answers the question. This conflicts with bundled deep-research's
   explicit no-checklist-filling rule. It is a plausible contributor to observed
   wasted work, not a causally isolated performance measurement. It also infers
   exclusion from several absences, treats pre-launch updates too categorically,
   and infers structural policy from sibling-model absence. Replace with scoped
   evidence sufficiency, explicit exclusion vs unconfirmed, documented aliases,
   and account probes only with user authorization through the host capability.

2. doctor-reputation-verification says to conclude '查无此人' when no evidence
   supports a match. web-scraping-js-rendered-china repeats it. The unified Skill
   says missing evidence is not nonexistence but retains that negative category.
   Use 'identity not confirmed in checked sources', not nonexistence. Do not
   rank surgical skill from title, membership or review volume. Confirm exact
   hospital/department/name, distinguish public credentials, subjective reviews
   and verified outcome evidence; mark sample bias and missing outcome data.

3. Unified/web scraping workflows hard-code sites as unavailable based on one
   day's experience, encourage repeated header/proxy escalation after access
   failures, and rely partly on a2KB page-size heuristic. Treat dated failures
   as expiring leads, not permanent exclusions. Keep allowlist, redirect/DNS,
   credential, resource and consent boundaries. Use configured public rendering
   capability only; no silent private-URL forwarding, login/CAPTCHA bypass or raw
   shell escape from gateway denial. Relevance/content markers matter, not bytes.

4. Release workflows over-expand simple version requests into full OS/features
   surveys. npm prose about removing prerelease suffixes before ordering can
   mislead: preserve full SemVer precedence, filter stable candidates separately,
   distinguish dist-tags from highest version and vendor support policy. Resolve
   published links instead of blindly guessing release-page URLs. No install or
   upgrade authority follows from a lookup.

5. Transit/unified workflows require two sources mechanically and sometimes
   count official republications as independent. Copies corroborate transcription,
   not independent factual origin. Scope validity checks to the asked claim,
   jurisdiction and time; missing current rules must stay unconfirmed.

6. Cleanup calls generated media, logs and diagnostic scripts temporary by type
   or filename. Those may be user deliverables or audit evidence. Require exact
   ownership/provenance, preview/approval, active-job exclusion, symlink/path
   confinement and recoverable removal; never generic glob-based deletion.

7. Grant workflow redirects startup founders to investment automatically; being
   a founder does not establish the requested funding type. Keep credits/grants/
   investment distinct, verify current official eligibility and windows, and do
   not submit applications or expose personal details without authorization.

## Adoption gate and order

First improve existing research/safe-access references and merge model availability;
then add generic release verification; then policy and safe cleanup; retain
medical/funding modules as optional until their domain-specific tests pass.
These are distribution candidates, not instructions to load every Skill each turn.
Use one primary Skill with references only as needed. Existing overlapping project
Skills must remain user-owned; propose an explicit migration/disable plan rather
than silently deleting them when installing a bundle.

Before adoption: provenance/license review, bounded rewrite, updated bundle hash
manifest/version, installed-package inclusion, positive/negative routing tests,
synthetic evidence tests (absence != exclusion, alias, stale/conflicting sources,
blocked pages), no-tools/no-authority-expansion tests and fresh-session A/B
measurement of quality, source usefulness, calls, tokens and latency. A safe
procedure should not inherit historical provider availability or doctor verdicts.

## Decision recorded

`evidence-verification-unified` replaces the ten overlapping learned entries as
the bundled user-facing workflow. The ten source Skills are not copied into the
bundle; their useful domain details can be added later as reviewed references.
The unified text explicitly avoids the source defects: it does not equate
missing search evidence with nonexistence, force four evidence classes, claim
medical quality from public reputation, or retry blocked sites indefinitely.

`session-workspace-cleanup` is not duplicate session management. `/session
clear` and `/session clear-all` operate on session state; cleanup operates on
temporary files inside an approved workspace. It is bundled for discoverability
but remains disabled by default because deletion needs an explicit user request
and confirmation. Its manifest hashes are recorded in `src/xdsh/skills/manifest.json`.
