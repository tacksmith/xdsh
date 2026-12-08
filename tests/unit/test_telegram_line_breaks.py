# ruff: noqa: RUF001
from xdsh.telegram.api import _markdown_to_telegram_html, _safe_rich_markdown
from xdsh.telegram.render import split_text


def test_plain_lines_become_explicit_markdown_breaks() -> None:
    assert _safe_rich_markdown("进度：完成\n当前：验证\n下一步：发布") == (
        "进度：完成  \n当前：验证  \n下一步：发布"
    )


def test_code_json_and_literal_backslash_n_are_not_rewritten() -> None:
    for source in (
        '```json\n{"x":"a\\nb"}\n```',
        '~~~python\nprint("a\\nb")\n~~~',
        '    first\n    second',
        'Use `a\\nb` literally.',
        '| a | b |\n| --- | --- |\n| x | y |',
        'An `inline\ncode` example',
    ):
        assert _safe_rich_markdown(source) == source


def test_blank_lines_and_existing_hard_breaks_stay_stable() -> None:
    for source in ("one\n\ntwo", "one  \ntwo", "one\\\ntwo", "# Title\ntext"):
        assert _safe_rich_markdown(source) == source
    source = "one\ntwo\nthree"
    once = _safe_rich_markdown(source)
    assert _safe_rich_markdown(once) == once


def test_standard_markdown_renderer_retains_visible_prose_breaks() -> None:
    import pytest

    parser = pytest.importorskip("markdown_it").MarkdownIt()
    source = "第一行\n第二行\n第三行"
    assert "<br" not in parser.render(source)
    assert parser.render(_safe_rich_markdown(source)).count("<br") == 2


def test_official_html_payload_preserves_blank_lines_and_escapes_literals() -> None:
    source = "# 标题\n\n**重点**\n\n零宽：\u200b；全角：\u3000"
    rendered = _markdown_to_telegram_html(source)
    assert rendered == (
        "<b>标题</b>\n\n<b>重点</b>\n零宽：\u200b；全角：\u3000"
    )
    assert "\n零宽" in rendered


def test_official_html_payload_does_not_double_escape_inline_code() -> None:
    assert _markdown_to_telegram_html("`<tag>`") == "<code>&lt;tag&gt;</code>"


def test_subheadings_get_one_blank_line_before_and_none_after() -> None:
    source = "摘要\n\n## 第一节\n\n内容\n\n**第二节**\n\n结论"
    assert _markdown_to_telegram_html(source) == (
        "摘要\n\n<b>第一节</b>\n内容\n\n<b>第二节</b>\n结论"
    )


def test_split_text_does_not_strip_blank_lines_at_chunk_boundaries() -> None:
    source = "a" * 4 + "\n\n" + "b" * 4
    chunks = split_text(source, limit=5)
    assert "".join(chunks) == source
    assert all(len(chunk) <= 5 for chunk in chunks)
