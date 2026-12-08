# Plan progress freshness — 2026-09-23

## Investigation and observed cause

The user reported real work advancing while the plan bar remained at 0%.
Read-only inspection of the latest eight Ubuntu 1080 Bot session journals found
three sessions with Todo snapshots. Replaying their official events through the
installed event normalizer preserved **8/8** snapshots. No transcript content or
credentials were copied. These observations do not establish historical
Telegram delivery latency, because the journals record runtime events, not
client rendering receipts.

One session had these actual snapshots in its first turn:

| Model step | Tool calls so far | Completed / total |
| --- | --- | --- |
| 4 | 4 | 0/3 |
| 30 | 31 | 2/3 |
| 31 | 32 | 3/3 |

The first two snapshots were **227.916 seconds** apart. The runtime did not
report intermediate Todo completion despite 26 model steps and 27 tool calls.
Another session recorded an initial 0/3 snapshot and no later Todo update.
Step counts are model iterations, not verified task milestones: they cannot
be converted into a truthful percentage.

Hypotheses checked:

1. **Producer reports Todo late:** supported by the journals above. The official
   RC2 `todo_write` description already asks for immediate whole-list updates,
   but model compliance is not guaranteed.
2. **Normalizer or UI throttling loses milestones:** the sampled normalization
   replay preserves all eight events. A controlled service-level test observes
   10%, 20%, 30% as separate edits before task completion, even inside the generic
   four-second throttle. This is not a claim about every live delivery.
3. **Unsupported status values:** not found in these samples; statuses are the
   official `pending`, `in_progress`, `completed` values.

The reproduced XDSH display defect compounds the producer gap: after 60 seconds
it showed a warning but still rendered the old percentage, Current, Next and
an increasingly stale ETA as if they described current work.

## Implemented correction

- Every runner receives an explicit native Todo update rule: at each evidence-
  supported milestone, send the full list before the next step, not end-only
  prose or batched final completions. No extra model request is introduced.
- An unfinished plan with no structured confirmation for 60 seconds becomes
  **plan sync pending**, with last-reported counts and age. The percentage bar,
  Current, Next and derived ETA are hidden until fresh evidence arrives.
  Real elapsed time, tool activity and outputs remain visible.
- A new, identical Todo snapshot is a real confirmation and refreshes freshness;
  an ordinary timer/tool event is not. Clearing a stale state requests an
  immediate update, while repeated fresh duplicates remain coalesced.
- The pending label is localized in all 13 supported languages. Final output
  still preserves unreconciled items; no fabricated 100% completion.

## Validation and residual limitation

The initial narrow regression command failed **6/6** cases with the actual old
0%/33%, obsolete Current/Next and misleading ETA visible in the failure output.
After the change, focused stale/fresh/terminal/locale tests pass, and the actual
Telegram service seam publishes 10%, 20%, 30% before its runner is released to
finish. Full acceptance and live rollout are recorded below after completion.

This fixes stale state being presented as live progress and strengthens the
producer instruction; it does **not** force a model to call Todo or prove that
a self-reported completion is correct. RC2's Todo API has no periodic-update
setting. Its queued `session/prompt` method is not a verified invisible in-turn
reminder channel; the fix deliberately does not enqueue extra user turns or
add a custom DSH plugin. If no new snapshot arrives, the honest state remains
pending rather than a guessed percentage.
