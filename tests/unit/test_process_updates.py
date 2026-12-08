from collections.abc import Mapping
from pathlib import Path

import pytest

from xdsh.core.events import FinishEvent, ReasoningEvent, TextEvent, ToolStartEvent
from xdsh.telegram.api import TelegramApiError, TelegramBotApi, TelegramRequestRejected
from xdsh.telegram.process_updates import ProcessUpdates
from xdsh.telegram.state import TelegramState, TelegramStateError


class Api:
    def __init__(self, fail: str = "", status: int | None = None) -> None:
        self.calls: list[tuple[str, object]] = []
        self.fail = fail
        self.status = status
        self.sent = 0

    async def send_silent_message(self, chat_id: int, text: str) -> int:
        self.sent += 1
        self.calls.append(("send", text))
        if self.fail == "send" or (self.fail == "card" and self.sent == 2):
            raise TelegramApiError("failed", status_code=self.status, retry_after_seconds=60)
        return 100 + self.sent

    async def delete_message(self, chat_id: int, message_id: int) -> None:
        self.calls.append(("delete", message_id))
        if self.fail == "delete":
            raise TelegramApiError("failed")


def feed(state: ProcessUpdates, text: str) -> None:
    state.accept(TextEvent(session_id="s", text=text))
    state.accept(ToolStartEvent(session_id="s", call_id="c", name="read"))


async def test_rotation_send_confirmation_precedes_old_card_deletion() -> None:
    api = Api()
    state = ProcessUpdates()
    state.claim_card(7)
    feed(state, "Confirmed the source; next verifying its date.")
    result = await state.publish(api, 42, "progress", 7, now=0)
    assert result == 102
    assert [c[0] for c in api.calls] == ["send", "send", "delete"]
    assert api.calls[-1] == ("delete", 7)
    feed(state, "Found another detail.")
    assert await state.publish(api, 42, "progress", result, now=1) == result
    assert len(api.calls) == 3
    await state.publish(api, 42, "progress", result, now=30)
    assert len(api.calls) == 6


@pytest.mark.parametrize("fail", ["send", "card", "delete"])
async def test_uncertainty_disables_rotation_without_unbounded_duplicate_sends(fail: str) -> None:
    api = Api(fail)
    state = ProcessUpdates()
    state.claim_card(7)
    feed(state, "Found evidence.")
    result = await state.publish(api, 42, "progress", 7, now=0)
    assert state.disabled
    count = len(api.calls)
    await state.publish(api, 42, "progress", result, now=100)
    assert len(api.calls) == count
    if fail != "delete":
        assert not any(method == "delete" for method, _ in api.calls)
        assert result == 7
    else:
        assert result == 102


async def test_rate_limit_retries_only_after_server_delay() -> None:
    api = Api("send", 429)
    state = ProcessUpdates()
    state.claim_card(7)
    feed(state, "Found evidence.")
    await state.publish(api, 42, "progress", 7, now=0)
    assert not state.disabled
    assert len(state.pending) == 1
    await state.publish(api, 42, "progress", 7, now=59)
    assert len(api.calls) == 1
    api.fail = ""
    await state.publish(api, 42, "progress", 7, now=60)
    assert len(api.calls) == 4


def test_modes_filter_deduplicate_and_never_capture_reasoning_or_final_answer() -> None:
    for mode, expected in (("off", 0), ("key", 1), ("all", 2)):
        state = ProcessUpdates(mode=mode)
        state.accept(ReasoningEvent(session_id="s", text="private reasoning"))
        feed(state, "I will read a page.")
        feed(state, "Found evidence.")
        feed(state, "Found evidence.")
        assert len(state.pending) == expected
        assert all("private" not in text for text in state.pending)
        state.accept(TextEvent(session_id="s", text="FINAL ANSWER"))
        state.accept(FinishEvent(session_id="s", reason="completed"))
        assert not state.pending


async def test_daily_renewal_and_final_no_rotation() -> None:
    state = ProcessUpdates(card_created=0)
    state.claim_card(7)
    api = Api()
    assert await state.publish(api, 42, "card", 7, now=86400) == 101
    assert api.calls == [("send", "card"), ("delete", 7)]
    state.accept(FinishEvent(session_id="s", reason="completed"))
    await state.publish(api, 42, "card", 101, now=172800)
    assert len(api.calls) == 2


def test_mode_is_owner_scoped_persistent_and_bounded(tmp_path: Path) -> None:
    state = TelegramState(tmp_path)
    assert state.load_process_mode(42) == "key"
    state.save_process_mode(42, "off")
    assert TelegramState(tmp_path).load_process_mode(42) == "off"
    assert state.load_process_mode(43) == "key"
    with pytest.raises(TelegramStateError):
        state.save_process_mode(42, "unknown")
    process = ProcessUpdates(mode="all")
    for i in range(100):
        feed(process, f"Public block {i}")
    assert process.disabled and len(process.pending) <= 16


async def test_actual_api_silent_payload_and_delete_confirmation() -> None:
    class CapturingApi(TelegramBotApi):
        def __init__(self) -> None:
            self.payloads: list[tuple[str, Mapping[str, object]]] = []

        async def _call(self, method: str, payload: Mapping[str, object], *,
                        network_timeout_seconds: float) -> object:
            self.payloads.append((method, payload))
            return True if method == "deleteMessage" else {"message_id": 7}

    api = CapturingApi()
    assert await api.send_silent_message(42, "**Finding**\nOne\n\nTwo") == 7
    payload = api.payloads[0][1]
    assert payload["disable_notification"] is True
    assert payload["parse_mode"] == "HTML"
    assert "<b>Finding</b>" in str(payload["text"])
    assert "\n\n" in str(payload["text"])
    await api.delete_message(42, 7)
    assert api.payloads[-1] == ("deleteMessage", {"chat_id": 42, "message_id": 7})


async def test_silent_api_does_not_plaintext_retry_rate_limit() -> None:
    class LimitedApi(TelegramBotApi):
        attempts = 0

        def __init__(self) -> None:
            pass

        async def _call(self, method: str, payload: Mapping[str, object], *,
                        network_timeout_seconds: float) -> object:
            self.attempts += 1
            raise TelegramRequestRejected("limited", status_code=429, retry_after_seconds=60)

    api = LimitedApi()
    with pytest.raises(TelegramApiError):
        await api.send_silent_message(42, "text")
    assert api.attempts == 1
