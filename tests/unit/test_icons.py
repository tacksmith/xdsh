from xdsh.core.icons import icon_catalog, semantic_icon
from xdsh.telegram.render import decorate_answer_icons


def test_semantic_icon_catalog_is_stable_and_bounded() -> None:
    catalog = icon_catalog()
    assert len(catalog) >= 30
    assert semantic_icon("phase.analysis") == "🔍"
    assert semantic_icon("tool.web") == "🌐"
    assert semantic_icon("unknown") == "🔹"
    assert all(value and "\n" not in value for value in catalog.values())


def test_icon_catalog_is_read_only() -> None:
    catalog = icon_catalog()
    try:
        catalog["phase.analysis"] = "x"  # type: ignore[index]
    except TypeError:
        pass
    else:
        raise AssertionError("icon catalog must be immutable")


def test_aggressive_and_llm_modes_decorate_prose_but_preserve_structured_data() -> None:
    answer = "# Result\n\n- First point\n- Second point"
    decorated = decorate_answer_icons(answer, "aggressive")
    assert "📌 # Result" in decorated
    assert "🔹 - First point" in decorated

    assert decorate_answer_icons('{"result": "ok"}', "llm") == '{"result": "ok"}'
    assert decorate_answer_icons("```json\n{\"result\": \"ok\"}\n```", "aggressive") \
        == "```json\n{\"result\": \"ok\"}\n```"
