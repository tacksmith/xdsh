from xdsh.core.events import FinishEvent, ToolResultEvent, ToolStartEvent
from xdsh.telegram.render import ProgressRenderer


def _start(
    call_id: str,
    name: str,
    arguments: dict[str, object],
    session: str = "s",
) -> ToolStartEvent:
    return ToolStartEvent(
        session_id=session,
        call_id=call_id,
        name=name,
        arguments=arguments,
    )


def test_key_action_card_summarizes_intent_not_commands() -> None:
    renderer = ProgressRenderer(language="zh-CN")
    renderer.accept(
        _start("1", "bash", {"command": "pytest tests/unit -q"}),
        elapsed_seconds=3,
    )
    renderer.accept(
        _start("2", "write", {"path": "/tmp/project/app.py"}),
        elapsed_seconds=4,
    )

    text = renderer.render_key_actions(final=False, elapsed_seconds=6)

    assert text is not None
    assert "🧭 关键操作" in text
    assert "运行测试" in text
    assert "写入文件 app.py" in text
    assert "pytest tests/unit" not in text
    assert "🔄" in text


def test_key_action_card_is_separate_from_the_progress_card() -> None:
    renderer = ProgressRenderer(language="zh-CN")
    renderer.accept(_start("1", "read", {"path": "/tmp/a.py"}), elapsed_seconds=1)

    progress = renderer.render(final=False, elapsed_seconds=2)
    actions = renderer.render_key_actions(final=False, elapsed_seconds=2)

    assert progress is not None
    assert "关键操作" not in progress
    assert actions is not None
    assert "🧭 关键操作" in actions
    assert "查看文件 a.py" in actions


def test_key_actions_switch_to_done_and_failed_icons() -> None:
    renderer = ProgressRenderer(language="zh-CN")
    renderer.accept(_start("ok", "bash", {"command": "ls"}), elapsed_seconds=0)
    renderer.accept(_start("bad", "bash", {"command": "pytest"}), elapsed_seconds=1)
    renderer.accept(
        ToolResultEvent(session_id="s", call_id="ok", name="bash"),
        elapsed_seconds=2,
    )
    renderer.accept(
        ToolResultEvent(session_id="s", call_id="bad", name="bash", is_error=True),
        elapsed_seconds=3,
    )

    text = renderer.render_key_actions(final=False, elapsed_seconds=4)

    assert text is not None
    assert "✅ 查看目录" in text
    assert "❌ 运行测试" in text


def test_key_action_trail_is_bounded_to_the_latest_six() -> None:
    renderer = ProgressRenderer(language="zh-CN")
    for index in range(10):
        renderer.accept(
            _start(str(index), "bash", {"command": f"step-{index}"}),
            elapsed_seconds=index,
        )

    text = renderer.render_key_actions(final=False, elapsed_seconds=10)

    assert text is not None
    assert text.count("执行命令") == 6


def test_finished_key_action_card_does_not_leave_a_running_marker() -> None:
    renderer = ProgressRenderer(language="zh-CN")
    renderer.accept(_start("1", "bash", {"command": "sleep"}), elapsed_seconds=0)
    renderer.accept(
        FinishEvent(session_id="s", reason="completed", final_text="done"),
        elapsed_seconds=5,
    )

    text = renderer.render_key_actions(final=True, elapsed_seconds=5)

    assert text is not None
    assert "🔄" not in text
    assert "✅" in text
