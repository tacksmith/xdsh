"""Exercise installed progress pacing without Telegram, credentials, or user state."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

from xdsh.telegram.api import TelegramApiError
from xdsh.telegram.render import format_elapsed
from xdsh.telegram.service import TelegramService, _TurnProgress


async def main() -> None:
    clock = [10.0]
    calls = []

    class Api:
        async def edit_message(self, chat_id, message_id, text):
            calls.append(clock[0])
            if len(calls) == 1:
                raise TelegramApiError("limited", status_code=429, retry_after_seconds=120)

    service = object.__new__(TelegramService)
    service.config = SimpleNamespace(progress_update_seconds=1, progress_heartbeat_seconds=1)
    service._api = Api()
    service._clock = lambda: clock[0]
    service._ui = lambda chat_id, **texts: texts["en"]
    service._progress_adaptive_seconds = 0
    service._progress_cooldown_until = 0
    service._progress_next_edit_at = 0

    def turn(key):
        return _TurnProgress(
            session_id=key, cwd=Path("/tmp"), model="fixture", effective_model="fixture",
            fallback_model=None, reasoning_effort="off", show_thinking=False,
            language="en", resume_context=None, started_at=0, turn_id=key, message_id=1,
        )

    await service._refresh_progress(1, turn("one"), force=True)
    other = turn("two")
    clock[0] = 129
    await service._refresh_progress(1, other, force=True)
    assert calls == [10]
    clock[0] = 130
    await service._refresh_progress(1, other, force=True)
    clock[0] = 131
    await service._refresh_progress(1, other, force=True)
    assert calls == [10, 130]
    clock[0] = 134
    await service._refresh_progress(1, other, force=True)
    clock[0] = 135
    await service._refresh_progress(1, other, force=True, final=True)
    assert calls == [10, 130, 134, 135]
    for language in ("zh-CN", "zh-TW", "en", "ja", "de"):
        assert format_elapsed(90001, language=language) != format_elapsed(90002, language=language)
    print("PASS installed progress: cross-turn cooldown, adaptive recovery, final, long clock")


if __name__ == "__main__":
    asyncio.run(main())
