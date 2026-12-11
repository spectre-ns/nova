"""Words people read: a required value of only spaces is empty; one helper says "a" or "an" and the plural; text is cut
at a word end; no Python class names in a block's failure."""
import pytest

from nova import fields, mcp, sandbox, schema


def test_a_required_text_of_only_spaces_is_refused_in_words():
    spec = [{"name": "what", "label": "What to change", "type": "text", "required": True}]
    with pytest.raises(fields.FieldError) as why:
        fields.coerce(spec, {"what": "   \n "})
    assert "What to change is required" in str(why.value)
    assert fields.coerce(spec, {"what": "  tighten the scope "})["what"] == "tighten the scope"


def test_a_required_list_of_only_spaces_is_refused():
    spec = [{"name": "tags", "label": "Tags", "type": "list", "required": True}]
    with pytest.raises(fields.FieldError):
        fields.coerce(spec, {"tags": " , "})


def test_a_tool_argument_of_only_spaces_is_missing():
    assert mcp.check_args({"required": ["query"], "properties": {"query": {"type": "string"}}}, {"query": "  "})


def test_the_article_comes_from_one_helper():
    assert schema.a_an("agency") == "an agency"
    assert schema.a_an("instrument") == "an instrument"
    assert schema.a_an("unit") == "a unit"
    assert schema.a_an("SOP") == "an SOP"
    assert schema.a_an("visit") == "a visit"


def test_a_count_says_its_noun_in_the_right_number():
    assert schema.counted(1, "signature") == "1 signature"
    assert schema.counted(2, "signature") == "2 signatures"
    assert schema.counted(0, "agency") == "0 agencies"
    assert schema.counted(1, "person", "people") == "1 person"
    assert schema.counted(3, "person", "people") == "3 people"


def test_text_is_cut_at_a_word_end():
    text = "Reviews each month's topics and picks the ones the company should answer"
    cut = schema.clip(text, 30)
    assert cut.endswith("…") and text.startswith(cut[:-1]) and cut[:-1] in ("Reviews each month's topics", "Reviews each month's topics and")
    assert schema.clip("short", 30) == "short"


def test_a_failing_block_is_told_in_words_not_class_names():
    with pytest.raises(sandbox.SandboxError) as why:
        sandbox.run_code("def run(input):\n    return {'x': 1 / 0}", {})
    assert "division by zero" in str(why.value) and "ZeroDivisionError" not in str(why.value)
