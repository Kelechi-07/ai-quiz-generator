import csv
import io
import json
import re
import sqlite3

import pytest
from docx import Document as DocxDocument

from app import create_app
from app.database import DatabaseManager
from app.exporter import questions_to_csv, questions_to_docx
from app.generator import BaseQuestionGenerator, GenerationError
from app.limits import GenerationLimits, RateLimitError
from app.models import Document, Question
from app.parser import (EmptyDocumentError, UnsupportedFileTypeError,
                        chunk_text, parse_file)
from app.validators import (ValidationError, validate_ai_questions,
                            validate_difficulty, validate_focus,
                            validate_pasted_text, validate_question_count,
                            validate_question_type, validate_text_length,
                            validate_title, validate_upload)

OPTIONS = {"A": "one", "B": "two", "C": "three", "D": "four"}
NOTES = "Cells are the basic unit of life. " * 10
QUOTE = "Cells are the basic unit of life"


class FakeGenerator(BaseQuestionGenerator):
    """Stands in for the AI so tests are fast, free and repeatable."""
    prompts = []

    def _call_ai(self, prompt):
        FakeGenerator.prompts.append(prompt)
        count = int(re.search(r"exactly (\d+)", prompt).group(1))
        items = []
        for i in range(count):
            if "Every question is a true or false" in prompt:
                options, answer = ["True", "False"], "A"
            else:
                options, answer = ["a", "b", "c", "d"], "B"
            items.append({"question": f"Question {i}?", "options": options, "answer": answer,
                          "explanation": "because", "source": QUOTE})
        return json.dumps(items)


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "DB_PATH": str(tmp_path / "test.db"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "GENERATOR_FACTORY": FakeGenerator,
        "LIMIT_WORKSPACE_PER_HOUR": 1000, "LIMIT_IP_PER_HOUR": 1000, "LIMIT_GLOBAL_PER_DAY": 1000,
    })


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db(tmp_path):
    return DatabaseManager(str(tmp_path / "db.db"))


def upload(client, name="notes.txt", data=NOTES.encode(), count="3", **extra):
    form = {"file": (io.BytesIO(data), name), "count": count, **extra}
    return client.post("/upload", follow_redirects=True,
                       content_type="multipart/form-data", data=form)


# ---------- Models ----------
def test_question_normalises_answer_letter():
    q = Question(1, " What? ", OPTIONS, "b", " why ", source=" quote ")
    assert (q.correct_answer, q.text, q.explanation, q.source) == ("B", "What?", "why", "quote")


def test_true_false_question_is_valid():
    q = Question(1, "Statement?", {"A": "True", "B": "False"}, "a")
    assert q.correct_answer == "A" and list(q.options) == ["A", "B"]


@pytest.mark.parametrize("text,options,answer", [
    ("", OPTIONS, "A"),
    ("Q?", {"A": "1", "B": "2", "C": "3"}, "A"),
    ("Q?", {**OPTIONS, "D": " "}, "A"),
    ("Q?", OPTIONS, "E"),
    ("Q?", {"A": "True", "B": "False"}, "C"),
])
def test_question_rejects_bad_data(text, options, answer):
    with pytest.raises(ValueError):
        Question(1, text, options, answer)


def test_document_rejects_empty_content():
    with pytest.raises(ValueError):
        Document("a.txt", "   ")


# ---------- Validators ----------
@pytest.mark.parametrize("name,size", [
    ("virus.exe", 100), ("a.txt", 0), ("a.txt", 6 * 1024 * 1024), ("", 10)])
def test_upload_rejected(name, size):
    with pytest.raises(ValidationError):
        validate_upload(name, size)


def test_upload_accepted_and_sanitised():
    assert validate_upload("My Notes.PDF", 1000) == "My_Notes.PDF"


def test_question_count_rules():
    assert validate_question_count(None) == 5
    assert validate_question_count(" 7 ") == 7
    for bad in ("abc", "0", "99"):
        with pytest.raises(ValidationError):
            validate_question_count(bad)


def test_short_text_rejected():
    with pytest.raises(ValidationError):
        validate_text_length("tiny")


def test_generation_option_validators():
    assert validate_difficulty(None) == "mixed" and validate_difficulty("HARD") == "hard"
    assert validate_question_type("") == "multiple_choice"
    assert validate_question_type("true_false") == "true_false"
    assert validate_focus("  cell\n biology  ") == "cell biology"
    assert len(validate_focus("x" * 500)) == 100
    assert validate_title("  ") == "Pasted notes" and validate_title("My  notes") == "My notes"
    for fn, bad in ((validate_difficulty, "impossible"), (validate_question_type, "essay")):
        with pytest.raises(ValidationError):
            fn(bad)
    with pytest.raises(ValidationError):
        validate_pasted_text("x" * 70000)


def test_ai_output_is_cleaned_and_bad_items_skipped():
    raw = '''```json
    [{"question": "Good?", "options": ["A) w", "B) x", "C) y", "D) z"], "answer": "x", "source": "a quote"},
     {"question": "Is it true?", "options": ["True", "False"], "answer": "True"},
     {"question": "Duplicate options", "options": {"A": "q", "B": "q", "C": "r", "D": "s"}, "answer": "A"},
     {"question": "Bad answer", "options": ["1", "2", "3", "4"], "answer": "Z"},
     {"question": "Three options", "options": ["1", "2", "3"], "answer": "A"}]
    ````'''
    result = validate_ai_questions(raw)
    assert len(result) == 2
    assert result[0]["correct_answer"] == "B" and result[0]["options"]["A"] == "w" and result[0]["source"] == "a quote"
    assert result[1]["options"] == {"A": "True", "B": "False"} and result[1]["correct_answer"] == "A"


@pytest.mark.parametrize("raw", ["", "not json", "[]", '"text"'])
def test_unusable_ai_output_raises(raw):
    with pytest.raises(ValidationError):
        validate_ai_questions(raw)


# ---------- Parser ----------
def test_parse_txt_and_docx(tmp_path):
    txt = tmp_path / "a.txt"
    txt.write_text("Hello  \n\n\n\nWorld")
    assert parse_file(str(txt)) == "Hello\n\nWorld"

    path = tmp_path / "a.docx"
    doc = DocxDocument()
    doc.add_paragraph("Photosynthesis")
    doc.save(str(path))
    assert parse_file(str(path)) == "Photosynthesis"


def test_parser_errors(tmp_path):
    empty = tmp_path / "e.txt"
    empty.write_text("   ")
    with pytest.raises(EmptyDocumentError):
        parse_file(str(empty))
    other = tmp_path / "x.exe"
    other.write_text("data")
    with pytest.raises(UnsupportedFileTypeError):
        parse_file(str(other))


def test_chunk_text_respects_limit():
    chunks = chunk_text("\n".join(["word " * 100] * 20), max_chars=1000)
    assert len(chunks) > 1 and all(len(c) <= 1000 for c in chunks)


# ---------- Database ----------
def test_document_and_question_crud(db):
    doc_id = db.add_document(Document("a.txt", NOTES, workspace_id="w1"))
    assert db.get_document(doc_id, "w1").filename == "a.txt"
    assert db.update_document(doc_id, "b.txt") and db.get_document(doc_id).filename == "b.txt"

    q_id = db.add_question(Question(doc_id, "Q?", OPTIONS, "A", source="quote"))
    assert db.get_question(q_id).options == OPTIONS and db.get_question(q_id).source == "quote"
    assert db.update_question(q_id, "New?", OPTIONS, "C", "why")
    assert db.get_question(q_id).correct_answer == "C" and db.get_question(q_id).source == "quote"
    with pytest.raises(ValueError):
        db.update_question(q_id, "", OPTIONS, "C")

    assert db.delete_question(q_id) and db.get_question(q_id) is None
    assert db.delete_document(doc_id) and db.get_document(doc_id) is None
    assert db.delete_document(doc_id) is False


def test_workspaces_are_private(db):
    doc_id = db.add_document(Document("a.txt", NOTES, workspace_id="w1"))
    assert db.get_document(doc_id, "w2") is None
    assert db.list_documents("w2") == [] and len(db.list_documents("w1")) == 1


def test_sharing_token_and_attempts(db):
    doc_id = db.add_document(Document("a.txt", NOTES, workspace_id="w1"))
    assert db.set_share_token(doc_id, "tok") and db.get_document_by_token("tok").id == doc_id
    db.set_share_token(doc_id, None)
    assert db.get_document_by_token("tok") is None and db.get_document_by_token("") is None
    db.add_attempt(doc_id, 3, 5)
    db.add_attempt(doc_id, 5, 5)
    assert [a["score"] for a in db.list_attempts(doc_id)] == [5, 3]


def test_deleting_document_deletes_questions_and_attempts(db):
    doc_id = db.add_document(Document("a.txt", NOTES, workspace_id="w1"))
    db.add_questions([Question(doc_id, f"Q{i}?", OPTIONS, "A") for i in range(3)])
    db.add_attempt(doc_id, 1, 3)
    db.delete_document(doc_id)
    assert db.get_questions(doc_id) == [] and db.list_attempts(doc_id) == []


def test_old_database_is_upgraded_automatically(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE documents (id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT NOT NULL, content TEXT NOT NULL, uploaded_at TEXT NOT NULL);
        CREATE TABLE questions (id INTEGER PRIMARY KEY AUTOINCREMENT, document_id INTEGER NOT NULL, text TEXT NOT NULL, options TEXT NOT NULL, correct_answer TEXT NOT NULL, explanation TEXT);
        INSERT INTO documents (filename, content, uploaded_at) VALUES ('old.txt', 'x', '2026-01-01T00:00:00');
        INSERT INTO questions (document_id, text, options, correct_answer, explanation) VALUES (1, 'Old?', '{"A":"1","B":"2","C":"3","D":"4"}', 'A', 'e');
    """)
    conn.commit()
    conn.close()
    upgraded = DatabaseManager(path)
    assert upgraded.get_questions(1)[0].source == "" and upgraded.list_documents("anyone") == []


# ---------- Rate limits ----------
def test_rate_limits_block_and_recover():
    limits = GenerationLimits(per_workspace_hour=2, per_ip_hour=10, global_per_day=100)
    limits.check("w", "ip", now=0)
    limits.check("w", "ip", now=1)
    with pytest.raises(RateLimitError):
        limits.check("w", "ip", now=2)
    limits.check("other", "ip", now=3)          # a different visitor is unaffected
    limits.check("w", "ip", now=3700)           # allowed again after an hour


def test_global_daily_limit():
    limits = GenerationLimits(per_workspace_hour=10, per_ip_hour=10, global_per_day=2)
    limits.check("a", "1", now=0)
    limits.check("b", "2", now=1)
    with pytest.raises(RateLimitError):
        limits.check("c", "3", now=2)


# ---------- Generator ----------
def test_generator_returns_requested_number_of_questions():
    questions = FakeGenerator().generate(1, NOTES, 4)
    assert len(questions) == 4 and all(isinstance(q, Question) for q in questions)


def test_generator_prompt_uses_options_and_keeps_only_real_sources():
    FakeGenerator.prompts.clear()
    questions = FakeGenerator().generate(1, NOTES, 2, difficulty="hard",
                                         qtype="true_false", focus="cell theory")
    prompt = FakeGenerator.prompts[0]
    assert "hard" in prompt and "cell theory" in prompt and "true or false" in prompt
    assert all(list(q.options) == ["A", "B"] and q.source == QUOTE for q in questions)

    class Inventor(FakeGenerator):
        def _call_ai(self, prompt):
            data = json.loads(super()._call_ai(prompt))
            data[0]["source"] = "A sentence that is nowhere in the notes"
            return json.dumps(data)

    assert Inventor().generate(1, NOTES, 2)[0].source == ""


def test_generator_rejects_bad_input():
    with pytest.raises(ValidationError):
        FakeGenerator().generate(1, "short", 3)
    with pytest.raises(ValidationError):
        FakeGenerator().generate(1, NOTES, 500)
    with pytest.raises(ValidationError):
        FakeGenerator().generate(1, NOTES, 3, difficulty="impossible")


def test_generator_reports_service_failure():
    class Broken(BaseQuestionGenerator):
        def _call_ai(self, prompt):
            raise GenerationError("service down")

    with pytest.raises(GenerationError):
        Broken().generate(1, NOTES, 3)


# ---------- Export ----------
def test_csv_blocks_formula_injection_and_handles_true_false():
    q = Question(1, "=EVIL()", {"A": "+1", "B": "-2", "C": "@x", "D": "ok"}, "A")
    tf = Question(1, "Statement?", {"A": "True", "B": "False"}, "B", source="quote")
    rows = list(csv.reader(io.StringIO(questions_to_csv([q, tf]).decode("utf-8-sig"))))
    assert rows[1][1] == "'=EVIL()" and rows[1][2] == "'+1"
    assert rows[2][4] == "" and rows[2][8] == "quote"


def test_docx_export_has_answer_key_only_when_asked():
    q = Question(1, "What?", OPTIONS, "B", "because")
    plain = "\n".join(p.text for p in DocxDocument(io.BytesIO(
        questions_to_docx("Quiz", [q]))).paragraphs)
    keyed = "\n".join(p.text for p in DocxDocument(io.BytesIO(
        questions_to_docx("Quiz", [q], include_answers=True))).paragraphs)
    assert "Answer key" not in plain and "Answer key" in keyed


# ---------- Web app: core flow ----------
def test_upload_generates_and_shows_questions(client):
    page = upload(client)
    assert page.status_code == 200 and b"Question 0?" in page.data and b"From your notes" in page.data


def test_paste_text_creates_a_document(client):
    page = client.post("/upload", follow_redirects=True, data={
        "pasted_text": NOTES, "title": "My pasted notes", "count": "2",
        "difficulty": "easy", "qtype": "true_false", "focus": ""})
    assert b"My pasted notes" in page.data and b"2 question(s) generated" in page.data


@pytest.mark.parametrize("name,data,message", [
    ("virus.exe", b"abc", b"Unsupported file type"),
    ("empty.txt", b"", b"empty"),
    ("short.txt", b"tiny", b"too little text"),
])
def test_bad_uploads_show_friendly_errors(client, name, data, message):
    assert message in upload(client, name, data).data


def test_nothing_provided_and_bad_options_show_errors(client):
    assert b"Choose a file or paste" in client.post("/upload", data={"count": "3"}, follow_redirects=True).data
    assert b"valid difficulty" in upload(client, difficulty="nope").data


def test_edit_and_delete_question(client):
    upload(client)
    form = {"text": "Edited?", "option_a": "1", "option_b": "2",
            "option_c": "3", "option_d": "4", "correct_answer": "C"}
    assert b"Question updated" in client.post("/question/1/edit", data=form, follow_redirects=True).data
    form["text"] = ""
    assert b"cannot be empty" in client.post("/question/1/edit", data=form).data
    assert b"Question deleted" in client.post("/question/1/delete", follow_redirects=True).data


def test_true_false_question_can_be_edited(client):
    client.post("/upload", data={"pasted_text": NOTES, "count": "1", "qtype": "true_false"})
    page = client.get("/question/1/edit")
    assert b"option_a" in page.data and b"option_c" not in page.data
    form = {"text": "Edited statement?", "option_a": "True", "option_b": "False", "correct_answer": "B"}
    assert b"Question updated" in client.post("/question/1/edit", data=form, follow_redirects=True).data


def test_export_downloads(client):
    upload(client)
    csv_response = client.get("/document/1/export/csv")
    assert csv_response.status_code == 200 and csv_response.mimetype == "text/csv"
    assert "wordprocessingml" in client.get("/document/1/export/docx?answers=1").mimetype
    assert client.get("/document/1/export/pdf").status_code == 404


def test_missing_pages_return_404(client):
    for url in ("/document/99", "/question/99/edit", "/nothing-here", "/s/unknown"):
        assert client.get(url).status_code == 404


# ---------- Web app: privacy, sharing, study, limits ----------
def test_each_browser_has_a_private_workspace(app, client):
    upload(client)
    other = app.test_client()
    assert b"notes.txt" not in other.get("/").data
    assert other.get("/document/1").status_code == 404
    assert other.post("/document/1/delete").status_code == 404
    assert other.get("/document/1/export/csv").status_code == 404
    assert other.get("/question/1/edit").status_code == 404
    assert other.post("/question/1/delete").status_code == 404
    assert other.post("/document/1/generate", data={"count": "2"}).status_code == 404
    assert client.get("/document/1").status_code == 200   # the owner still has access


def test_sharing_gives_read_only_access_and_can_be_stopped(app, client):
    upload(client)
    page = client.post("/document/1/share", follow_redirects=True)
    token = re.search(rb"/s/([\w-]+)", page.data).group(1).decode()

    visitor = app.test_client()
    shared = visitor.get(f"/s/{token}")
    assert shared.status_code == 200 and b"shared quiz" in shared.data and b"Question 0?" in shared.data
    assert b"/edit" not in shared.data and b"/delete" not in shared.data
    assert visitor.get("/document/1").status_code == 404               # still not theirs
    assert visitor.post("/document/1/attempts", json={"score": 1, "total": 2}).status_code == 404

    client.post("/document/1/share", data={"action": "stop"})
    assert visitor.get(f"/s/{token}").status_code == 404


def test_practice_and_flashcard_pages_load(client):
    upload(client)
    assert b"Practice" in client.get("/document/1/study").data
    cards = client.get("/document/1/study?mode=flashcards")
    assert cards.status_code == 200 and b"flashcards" in cards.data
    client.post("/document/1/generate", data={"count": "1", "replace": "1"})
    client.post("/question/1/delete")
    for question_id in (2, 3, 4):
        client.post(f"/question/{question_id}/delete")
    assert b"Generate some questions first" in client.get("/document/1/study", follow_redirects=True).data


def test_practice_scores_are_saved_and_validated(client):
    upload(client)
    assert client.post("/document/1/attempts", json={"score": 2, "total": 3}).get_json() == {"ok": True}
    page = client.get("/document/1")
    assert b"2/3" in page.data and b"67%" in page.data
    for bad in ({"score": 5, "total": 3}, {"score": -1, "total": 3}, {"score": "a", "total": 3}, {}, {"score": True, "total": 3}):
        assert client.post("/document/1/attempts", json=bad).status_code == 400


def test_generation_limit_message_is_shown(tmp_path):
    limited = create_app({
        "TESTING": True, "DB_PATH": str(tmp_path / "l.db"), "UPLOAD_FOLDER": str(tmp_path / "u"),
        "GENERATOR_FACTORY": FakeGenerator,
        "LIMIT_WORKSPACE_PER_HOUR": 1, "LIMIT_IP_PER_HOUR": 100, "LIMIT_GLOBAL_PER_DAY": 100,
    }).test_client()
    assert b"question(s) generated" in upload(limited).data
    blocked = upload(limited)
    assert b"quiz generations for this hour" in blocked.data and b"notes.txt" in blocked.data  # document still saved