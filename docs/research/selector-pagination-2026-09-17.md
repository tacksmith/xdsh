# Telegram selector pagination regression

## Symptom and root cause

A single model catalog/session page callback produced a second selector message.
The authenticated callback handler discarded the original message ID; every menu
used the common send-only path. The Bot API edit seam also lacked reply_markup.
It was not duplicate delivery: one callback deterministically sent one extra card.

`pytest -q tests/unit/test_telegram.py -k selector_pagination_edits_original_message`
first reproduced both cases (message count2 instead of1), then passed after repair.

## Repair and boundaries

- Preserve authenticated callback chat/message origin in an instance ContextVar.
- The same callback task edits one-card keyboard replies, including updated buttons.
- Spawned background tasks cannot inherit permission to edit that card: task
  identity must match. Ordinary commands and plain confirmations keep normal delivery.
- Missing message IDs retain compatibility with older/internal callback fixtures.
- Uncertain/failed edits never trigger a duplicate-card resend. User can retry
  navigation or reopen the command if a message is no longer editable.
- Session pages use bounded list summaries with exact active-session details.
  Max-length model and fallback IDs previously split a page into two messages;
  the13-locale boundary test now requires exactly one card.

## Prevention

Tests must use real Telegram callback shapes including message_id and verify both
message count AND updated keyboard payload. Existing synthetic callbacks lacked
message_id and only asserted button text, so they could not detect this regression.
The shared transport fix covers single-card keyboard navigation instead of only
special-casing the model catalog. No raw answers, credentials, or callback actions
are translated, replayed, or modified by this change.
