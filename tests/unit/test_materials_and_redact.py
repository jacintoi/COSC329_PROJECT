"""Document reading, task estimates, and credential redaction."""

from study_planner.materials import MaterialRecord, extract_document, public_resource_lines, suggest_tasks
from study_planner.redact import redact

LECTURE = (
    "Practice inverse-CDF sampling\n"
    "Lecture 6\n"
    "pp. 4-7\n\n"
    "Walk through the inverse transform for an exponential random variable and compare the "
    "histogram with the target density."
)


def test_text_and_unknown_files():
    text, readable, reason = extract_document("notes.md", LECTURE.encode())
    assert readable is True
    assert reason == ""
    assert "inverse-CDF" in text
    short_text, short_ok, short_reason = extract_document("tiny.txt", b"too short")
    assert short_text == "too short"
    assert short_ok is False
    assert "manually" in short_reason
    unknown, unknown_ok, unknown_reason = extract_document("slides.pptx", b"binary")
    assert unknown == ""
    assert unknown_ok is False
    assert "cannot be read" in unknown_reason


def test_unreadable_material_does_not_invent_tasks():
    material = MaterialRecord(id="m1", kind="pdf", title="scan", concept_names=["Core"], text="", readable=False)
    assert suggest_tasks(material, ["Core"]) == []


def test_public_resources_omit_private_notes():
    materials = [
        MaterialRecord(id="n", kind="note", title="Private", text="SECRET_NOTE_BODY", readable=True),
        MaterialRecord(id="u", kind="url", title="Notes", url="https://example.edu/notes"),
        MaterialRecord(id="f", kind="text", title="Lecture 6", filename="lecture6.txt", readable=True),
    ]
    lines = public_resource_lines(materials)
    assert "SECRET_NOTE_BODY" not in lines
    assert "Notes: https://example.edu/notes" in lines
    assert "Lecture 6" in lines


def test_redact_hides_bearer_tokens_and_google_access_tokens():
    text = "Authorization Bearer ya29.secret-token access_token=abcd1234 leftover"
    cleaned = redact(text)
    assert "ya29.secret-token" not in cleaned
    assert "abcd1234" not in cleaned
    assert "[redacted]" in cleaned
    assert "leftover" in cleaned
