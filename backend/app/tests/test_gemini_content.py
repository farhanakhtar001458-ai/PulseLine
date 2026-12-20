from __future__ import annotations

from types import SimpleNamespace

from app.models import AIConversation
from app.services.assistant_service import _finalize
from app.services.gemini_service import coerce_text, repair_legacy_text


def test_content_blocks_render_as_plain_text_only():
    """Gemini 3 returns content blocks; the reasoning signature must never be shown."""
    content = [{
        "type": "text",
        "text": "I do not have verified information about that in my current records.",
        "extras": {"signature": "EqQBCqEBAVjVB3vyL5/PFb4Ipazq1KwhzT7HayVnZ..."},
    }]
    text = coerce_text(content)
    assert text == "I do not have verified information about that in my current records."
    assert "signature" not in text
    assert "{'type'" not in text


def test_multiple_text_blocks_are_joined_and_non_text_blocks_dropped():
    content = [
        {"type": "text", "text": "First paragraph."},
        {"type": "thinking", "thinking": "internal reasoning"},
        {"type": "text", "text": "hidden thought", "thought": True},
        {"type": "text", "text": "Second paragraph.", "extras": {"signature": "abc"}},
    ]
    assert coerce_text(content) == "First paragraph.\n\nSecond paragraph."


def test_strings_and_single_blocks_pass_through():
    assert coerce_text("  plain answer  ") == "plain answer"
    assert coerce_text({"text": "single block"}) == "single block"
    assert coerce_text({"content": [{"type": "text", "text": "nested"}]}) == "nested"


def test_langchain_message_objects_are_unwrapped():
    message = SimpleNamespace(content=[{"type": "text", "text": "from langchain"}])
    assert coerce_text(message) == "from langchain"


def test_unknown_structures_collapse_to_empty_instead_of_a_repr():
    assert coerce_text(None) == ""
    assert coerce_text({"unknown": "value"}) == ""
    assert coerce_text([]) == ""


def test_finalize_stores_plain_text_when_a_provider_sends_blocks(client, db):
    conversation = AIConversation(title="content-block test", language="en")
    db.add(conversation)
    db.commit()

    result = _finalize(
        db,
        conversation,
        [{"type": "text", "text": "Plain answer from the model.", "extras": {"signature": "sig"}}],
        [],
        ["llm_grounded_answer"],
        "langchain:gemini",
        "en",
    )
    assert result["answer"] == "Plain answer from the model."

    from app.models import AIMessage

    message = db.get(AIMessage, result["message_id"])
    assert message is not None
    assert message.content == "Plain answer from the model."
    assert "signature" not in message.content


def test_legacy_dict_repr_in_history_is_repaired():
    legacy = (
        "{'type': 'text', 'text': 'Contact a clinician for guidance.\\n\\nThis is guidance, "
        "not a diagnosis.', 'extras': {'signature': 'EqQBCqEBAVjVB3vyL5/PFb4Ipazq'}}"
    )
    repaired = repair_legacy_text(legacy)
    assert repaired == "Contact a clinician for guidance.\n\nThis is guidance, not a diagnosis."
    assert "signature" not in repaired


def test_legacy_repair_leaves_normal_text_and_junk_untouched():
    assert repair_legacy_text("Normal answer with {braces} inside.") == "Normal answer with {braces} inside."
    assert repair_legacy_text("{not valid python}") == "{not valid python}"
