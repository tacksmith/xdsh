"""Offline installed-package answer/transport assertions; no Telegram traffic."""
from __future__ import annotations

import json

from xdsh.core.events import FinishEvent
from xdsh.telegram.api import _safe_rich_markdown
from xdsh.telegram.render import TurnRenderer
from xdsh.telegram.service import TelegramService


def main() -> None:
    assert _safe_rich_markdown("one\ntwo\nthree") == "one  \ntwo  \nthree"
    literal = '```json\n{"text":"a\\nb"}\n```'
    assert _safe_rich_markdown(literal) == literal
    renderer = TurnRenderer(max_answer_chars=1000, original_request="Return only JSON")
    renderer.text_parts = [literal]
    renderer.finish = FinishEvent(session_id="synthetic", reason="completed")
    renderer.apply_output_contract()
    messages = object.__new__(TelegramService)._terminal_messages(
        renderer, outcome="completed", error_text=None,
    )
    assert len(messages) == 1 and messages[0].kind == "text"
    assert messages[0].text == '{"text":"a\\nb"}'
    assert json.loads(messages[0].text) == {"text": "a\nb"}
    print(json.dumps({"prose_breaks": True, "literal_escapes": True,
                      "json_outbox_plain": True, "telegram_requests": 0}))


if __name__ == "__main__":
    main()
