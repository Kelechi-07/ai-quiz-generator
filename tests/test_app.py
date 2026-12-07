import csv
import io
import json
import re

import pytest
from docx import Document as DocxDocument

from app import create_app
from app.database import DatabaseManager
from app.exporter import questions_to_csv, questions_to_docx
from app.generator import BaseQuestionGenerator, GenerationError
from app.models import Document, Question
from app.parser import (EmptyDocumentError, UnsupportedFileTypeError,
                        chunk_text, parse_file)
from app.validators import (ValidationError, validate_ai_questions,
                            validate_question_count, validate_text_length,
                            validate_upload)

OPTIONS = {"A": "one", "B": "two", "C": "three", "D": "four"}
NOTES = "Cells are the basic unit of life. " * 10


class FakeGenerator(BaseQuestionGenerator):
    """Stands in for the AI so tests are fast, free and repeatable."""

    def _call_ai(self, prompt):
        count = int(re.search(r"exactly (\d+)", prompt).group(1))
        return json.dumps([
            {"question": f"Question {i}?", "options": ["a", "b", "c", "d"],
             "answer": "B", "explanation": "because"} for i in range(count)])


@pytest.fixture
def db(tmp_path):
    return DatabaseManager(str(tmp_path / "test.db"))


@pytest.fixture
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "DB_PATH": str(tmp_path / "test.db"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "GENERATOR_FACTORY": FakeGenerator,
    })
    return app.test_client()


def upload(client, name="notes.txt", data=NOTES.encode(), count="3"):
    return client.post("/upload", follow_redirects=True,
                       content_type="multipart/form-data",
                       data={"file": (io.BytesIO(data), name), "count": count})


# ---------- Models ----------
def test_question_normalises_answer_letter():
    q = Question(1, " What? ", OPTIONS, "b", " why ")
    assert q.correct_answer == "B" and q.text == "What?" and q.explanation == "why"


@pytest.mark.parametrize("text,options,answer", [
    ("", OPTIONS, "A"),
    ("Q?", {"A": "1", "B": "2"}, "A"),
    ("Q?", {**OPTIONS, "D": " "}, "A"),
    ("Q?", OPTIONS, "E"),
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


def test_ai_output_is_cleaned_and_bad_items_skipped():
    raw = '''```json
    [{"question": "Good?", "options": ["A) w", "B) x", "C) y", "D) z"], "answer": "x"},
     {"question": "Duplicate options", "options": {"A": "q", "B": "q", "C": "r", "D": "s"}, "answer": "A"},
     {"question": "Bad answer", "options": ["1", "2", "3", "4"], "answer": "Z"}]
    ```'''
    result = validate_ai_questions(raw)
    assert len(result) == 1
    assert result[0]["correct_answer"] == "B" and result[0]["options"]["A"] == "w"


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


# ---------- Database CRUD ----------
def test_document_and_question_crud(db):
    doc = Document("a.txt", NOTES)
    doc_id = db.add_document(doc)
    assert db.get_document(doc_id).filename == "a.txt"
    assert db.update_document(doc_id, "b.txt") and db.get_document(doc_id).filename == "b.txt"

    q_id = db.add_question(Question(doc_id, "Q?", OPTIONS, "A"))
    assert db.get_question(q_id).options == OPTIONS
    assert db.update_question(q_id, "New?", OPTIONS, "C", "why")
    assert db.get_question(q_id).correct_answer == "C"
    with pytest.raises(ValueError):
        db.update_question(q_id, "", OPTIONS, "C")

    assert db.delete_question(q_id) and db.get_question(q_id) is None
    assert db.delete_document(doc_id) and db.get_document(doc_id) is None
    assert db.delete_document(doc_id) is False


def test_deleting_document_deletes_its_questions(db):
    doc_id = db.add_document(Document("a.txt", NOTES))
    db.add_questions([Question(doc_id, f"Q{i}?", OPTIONS, "A") for i in range(3)])
    db.delete_document(doc_id)
    assert db.get_questions(doc_id) == []


# ---------- Generator ----------
def test_generator_returns_requested_number_of_questions():
    questions = FakeGenerator().generate(1, NOTES, 4)
    assert len(questions) == 4 and all(isinstance(q, Question) for q in questions)


def test_generator_rejects_bad_input():
    with pytest.raises(ValidationError):
        FakeGenerator().generate(1, "short", 3)
    with pytest.raises(ValidationError):
        FakeGenerator().generate(1, NOTES, 500)


def test_generator_reports_service_failure():
    class Broken(BaseQuestionGenerator):
        def _call_ai(self, prompt):
            raise GenerationError("service down")

    with pytest.raises(GenerationError):
        Broken().generate(1, NOTES, 3)


# ---------- Export ----------
def test_csv_blocks_formula_injection():
    q = Question(1, "=EVIL()", {"A": "+1", "B": "-2", "C": "@x", "D": "ok"}, "A")
    rows = list(csv.reader(io.StringIO(questions_to_csv([q]).decode("utf-8-sig"))))
    assert rows[1][1] == "'=EVIL()" and rows[1][2] == "'+1"


def test_docx_export_has_answer_key_only_when_asked():
    q = Question(1, "What?", OPTIONS, "B", "because")
    plain = "\n".join(p.text for p in DocxDocument(io.BytesIO(
        questions_to_docx("Quiz", [q]))).paragraphs)
    keyed = "\n".join(p.text for p in DocxDocument(io.BytesIO(
        questions_to_docx("Quiz", [q], include_answers=True))).paragraphs)
    assert "Answer key" not in plain and "Answer key" in keyed


# ---------- Web app ----------
def test_upload_generates_and_shows_questions(client):
    page = upload(client)
    assert page.status_code == 200 and b"Question 0?" in page.data


@pytest.mark.parametrize("name,data,message", [
    ("virus.exe", b"abc", b"Unsupported file type"),
    ("empty.txt", b"", b"empty"),
    ("short.txt", b"tiny", b"too little text"),
])
def test_bad_uploads_show_friendly_errors(client, name, data, message):
    assert message in upload(client, name, data).data


def test_edit_and_delete_question(client):
    upload(client)
    form = {"text": "Edited?", "option_a": "1", "option_b": "2",
            "option_c": "3", "option_d": "4", "correct_answer": "C"}
    assert b"Question updated" in client.post("/question/1/edit", data=form,
                                              follow_redirects=True).data
    form["text"] = ""
    assert b"cannot be empty" in client.post("/question/1/edit", data=form).data
    assert b"Question deleted" in client.post("/question/1/delete",
                                              follow_redirects=True).data


def test_export_downloads(client):
    upload(client)
    csv_response = client.get("/document/1/export/csv")
    assert csv_response.status_code == 200 and csv_response.mimetype == "text/csv"
    docx_response = client.get("/document/1/export/docx?answers=1")
    assert "wordprocessingml" in docx_response.mimetype
    assert client.get("/document/1/export/pdf").status_code == 404


def test_missing_pages_return_404(client):
    for url in ("/document/99", "/question/99/edit", "/nothing-here"):
        assert client.get(url).status_code == 404
