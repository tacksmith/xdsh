from xdsh.core.events import ErrorEvent, FinishEvent, TextEvent
from xdsh.core.presentation import ConsoleProgressRenderer, ConsoleTurnRenderer
from xdsh.core.product_control import safe_exception_text, safe_outbound_text


def test_console_error_notice_says_when_no_answer_was_retained() -> None:
    renderer = ConsoleTurnRenderer()

    progress = renderer.accept(
        ErrorEvent(
            session_id="session",
            code="DSH_TURN_ERROR",
            message="provider detail",
        )
    )
    renderer.accept(FinishEvent(session_id="session", reason="error"))

    assert progress == "❌ 執行錯誤 (DSH_TURN_ERROR)"
    assert renderer.terminal_notice() == (
        "執行錯誤 (DSH_TURN_ERROR); 目前沒有可保留的輸出。"
    )


def test_console_rate_limit_notice_keeps_partial_answer_and_bounded_backoff() -> None:
    renderer = ConsoleTurnRenderer()
    renderer.accept(TextEvent(session_id="session", text="partial answer"))
    renderer.accept(
        ErrorEvent(
            session_id="session",
            code="RATE_LIMIT_EXHAUSTED",
            message="provider detail",
            status_code=429,
            retry_after_seconds=999.0,
        )
    )
    renderer.accept(FinishEvent(session_id="session", reason="error"))

    assert renderer.terminal_notice() == (
        "執行錯誤 (HTTP 429 限流); 已保留部分輸出。退避 120.0s。"
    )


def test_console_error_label_is_safe_and_does_not_expose_assignment_values() -> None:
    renderer = ConsoleTurnRenderer()
    progress = renderer.accept(
        ErrorEvent(
            session_id="session",
            code="provider/path\nTOKEN=secret-value",
            message="private provider detail",
        )
    )
    renderer.accept(FinishEvent(session_id="session", reason="error"))

    assert progress == "❌ 執行錯誤 (provider_path_TOKEN_REDACTED)"
    notice = renderer.terminal_notice()
    assert notice == (
        "執行錯誤 (provider_path_TOKEN_REDACTED); 目前沒有可保留的輸出。"
    )
    assert "secret-value" not in (progress or "")
    assert "private provider detail" not in notice


def test_console_progress_error_label_uses_the_same_safe_metadata() -> None:
    renderer = ConsoleProgressRenderer()
    renderer.accept(
        ErrorEvent(
            session_id="session",
            code="provider/path\nTOKEN=secret-value",
            message="private provider detail",
        )
    )

    rendered = renderer.render(elapsed_seconds=1, final=True, one_line=True)

    assert "provider_path_TOKEN_REDACTED" in rendered
    assert "secret-value" not in rendered


def test_console_error_label_redacts_private_key_blocks() -> None:
    renderer = ConsoleTurnRenderer()
    progress = renderer.accept(
        ErrorEvent(
            session_id="session",
            code=(
                "provider failed -----BEGIN PRIVATE KEY-----secret-material"
                "-----END PRIVATE KEY-----"
            ),
            message="private provider detail",
        )
    )

    assert progress == "❌ 執行錯誤 (provider_failed_REDACTED_PRIVATE_KEY)"
    assert "secret-material" not in (progress or "")


def test_console_terminal_finish_reason_is_safe_metadata() -> None:
    renderer = ConsoleTurnRenderer()
    renderer.accept(
        FinishEvent(
            session_id="session",
            reason="provider failed\nTOKEN=secret-value",
        )
    )

    assert renderer.terminal_notice() == (
        "DSH 結束狀態: provider_failed_TOKEN_REDACTED。"
    )


def test_safe_outbound_text_redacts_json_secrets_and_bounds_payload() -> None:
    value = '{"api_key":"secret-value","nested":{"access_token":"another"}}'

    safe = safe_outbound_text(value)

    assert "secret-value" not in safe
    assert "another" not in safe
    assert '"api_key":"[REDACTED]"' in safe
    assert '"access_token":"[REDACTED]"' in safe


def test_safe_outbound_text_redacts_escaped_json_secrets() -> None:
    value = r'{\"token\":\"escaped-secret\",\"nested\":{\\"api_key\\":\\"double-escaped\\"}}'

    safe = safe_outbound_text(value)

    assert "escaped-secret" not in safe
    assert "double-escaped" not in safe
    assert safe.count("[REDACTED]") == 2


def test_safe_outbound_text_removes_control_injection_and_caps_text() -> None:
    safe = safe_outbound_text("ok\x00\x1b[31m" + "x" * 20, max_chars=12)

    assert "\x00" not in safe
    assert "\x1b" not in safe
    assert len(safe) == 12
    assert safe.endswith("…")


def test_safe_exception_text_redacts_provider_details_and_bounds_output() -> None:
    error = RuntimeError(
        '{"error":"upstream", "api_key":"secret-value"}\x00' + "x" * 200
    )

    safe = safe_exception_text(error, max_chars=80)

    assert len(safe) == 80
    assert "secret-value" not in safe
    assert "[REDACTED]" in safe


def test_safe_exception_text_falls_back_when_exception_string_is_broken() -> None:
    class BrokenError(RuntimeError):
        def __str__(self) -> str:
            raise ValueError("cannot render")

    assert safe_exception_text(BrokenError(), max_chars=40) == "BrokenError"
