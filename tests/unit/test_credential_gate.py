from __future__ import annotations

from xdsh.core.credential_gate import CredentialApprovalGate
from xdsh.core.product_control import redact_sensitive_text


def test_gate_is_one_shot_bound_to_owner_and_keeps_prompt_out_of_repr() -> None:
    now = [100.0]
    gate = CredentialApprovalGate(
        clock=lambda: now[0],
        token_factory=lambda: "approval-token",
    )
    pending = gate.stage(
        chat_id=42,
        user_id=7,
        session_key="main",
        text="用 API_KEY=super-secret-value 執行一次任務",
    )

    assert "super-secret-value" not in repr(pending)
    assert gate.approve(chat_id=42, user_id=8, token=pending.token) is None
    approved = gate.approve(chat_id=42, user_id=7, token=pending.token)
    assert approved is not None and approved.state == "approved"
    assert gate.approve(chat_id=42, user_id=7, token=pending.token) is None
    consumed = gate.take_approved(chat_id=42, user_id=7)
    assert consumed is not None and consumed.text == pending.text
    assert gate.take_approved(chat_id=42, user_id=7) is None
    assert gate.pending_count() == 0


def test_gate_expires_and_replaces_without_persisting_anything() -> None:
    now = [0.0]
    gate = CredentialApprovalGate(
        clock=lambda: now[0],
        ttl_seconds=30.0,
        token_factory=iter(("first-token", "second-token")).__next__,
    )
    first = gate.stage(
        chat_id=42,
        user_id=7,
        session_key="main",
        text="TOKEN=first-secret-value",
    )
    second = gate.stage(
        chat_id=42,
        user_id=7,
        session_key="main",
        text="TOKEN=second-secret-value",
    )
    assert second.token != first.token
    assert gate.approve(chat_id=42, user_id=7, token=first.token) is None

    now[0] = 31.0
    assert gate.approved_user_id(42) is None
    assert gate.pending_count() == 0


def test_gate_rejects_non_credential_text() -> None:
    gate = CredentialApprovalGate()

    try:
        gate.stage(
            chat_id=42,
            user_id=7,
            session_key="main",
            text="普通任务",
        )
    except ValueError as error:
        assert "credential" in str(error)
    else:
        raise AssertionError("non-credential text must not create an approval")


def test_shared_redactor_covers_url_passwords_and_private_key_blocks() -> None:
    text = (
        "https://alice:password@example.test/ "
        "-----BEGIN PRIVATE KEY-----secret-----END PRIVATE KEY-----"
    )

    redacted = redact_sensitive_text(text)

    assert "password" not in redacted
    assert "secret" not in redacted
    assert "[REDACTED]" in redacted
    assert "[REDACTED PRIVATE KEY]" in redacted
