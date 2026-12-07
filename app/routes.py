import io
import os
import uuid

from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, send_file, url_for)
from werkzeug.utils import secure_filename

from app.exporter import questions_to_csv, questions_to_docx


from app.generator import GenerationError
from app.models import Document
from app.parser import ParserError, parse_file
from app.validators import (DEFAULT_QUESTIONS, MAX_QUESTIONS, MIN_QUESTIONS,
                            ValidationError, validate_question_count,
                            validate_text_length, validate_upload)

bp = Blueprint("main", __name__)


# ---------- Helpers ----------
def get_db():
    return current_app.extensions["db"]


def get_document_or_404(doc_id):
    document = get_db().get_document(doc_id)
    if document is None:
        abort(404)
    return document


def get_question_or_404(question_id):
    question = get_db().get_question(question_id)
    if question is None:
        abort(404)
    return question


def generate_and_store(document, count, replace=False):
    """Ask the AI for questions and save them. Returns True on success."""
    try:
        generator = current_app.config["GENERATOR_FACTORY"]()
        questions = generator.generate(document.id, document.content, count)
    except (GenerationError, ValidationError) as error:
        flash(f"Questions could not be generated: {error}", "warning")
        return False

    db = get_db()
    if replace:
        for old in db.get_questions(document.id):
            db.delete_question(old.id)
    db.add_questions(questions)
    flash(f"{len(questions)} question(s) generated.", "success")
    return True


# ---------- Home and upload ----------
@bp.route("/")
def index():
    return render_template(
        "index.html",
        documents=get_db().list_documents(),
        default_count=DEFAULT_QUESTIONS,
        min_q=MIN_QUESTIONS,
        max_q=MAX_QUESTIONS,
    )


@bp.route("/upload", methods=["POST"])
def upload():
    file = request.files.get("file")
    if file is None or not file.filename:
        flash("Please choose a file to upload.", "danger")
        return redirect(url_for("main.index"))

    try:
        count = validate_question_count(request.form.get("count"))

        file.stream.seek(0, os.SEEK_END)
        size = file.stream.tell()
        file.stream.seek(0)
        safe_name = validate_upload(file.filename, size)

        path = os.path.join(current_app.config["UPLOAD_FOLDER"],
                            f"{uuid.uuid4().hex}_{safe_name}")
        file.save(path)
        try:
            text = validate_text_length(parse_file(path))
        finally:
            if os.path.exists(path):
                os.remove(path)  # only the extracted text is kept

        document = Document(safe_name, text)
        get_db().add_document(document)
    except (ValidationError, ParserError) as error:
        flash(str(error), "danger")
        return redirect(url_for("main.index"))

    generate_and_store(document, count)
    return redirect(url_for("main.view_document", doc_id=document.id))


# ---------- Documents ----------
@bp.route("/document/<int:doc_id>")
def view_document(doc_id):
    document = get_document_or_404(doc_id)
    return render_template(
        "document.html",
        document=document,
        questions=get_db().get_questions(doc_id),
        default_count=DEFAULT_QUESTIONS,
        min_q=MIN_QUESTIONS,
        max_q=MAX_QUESTIONS,
    )


@bp.route("/document/<int:doc_id>/generate", methods=["POST"])
def generate(doc_id):
    document = get_document_or_404(doc_id)
    try:
        count = validate_question_count(request.form.get("count"))
    except ValidationError as error:
        flash(str(error), "danger")
    else:
        generate_and_store(document, count,
                           replace=request.form.get("replace") == "1")
    return redirect(url_for("main.view_document", doc_id=doc_id))


@bp.route("/document/<int:doc_id>/rename", methods=["POST"])
def rename_document(doc_id):
    get_document_or_404(doc_id)
    try:
        get_db().update_document(doc_id, request.form.get("filename", ""))
    except ValueError as error:
        flash(str(error), "danger")
    else:
        flash("Document renamed.", "success")
    return redirect(url_for("main.view_document", doc_id=doc_id))


@bp.route("/document/<int:doc_id>/delete", methods=["POST"])
def delete_document(doc_id):
    get_document_or_404(doc_id)
    get_db().delete_document(doc_id)
    flash("Document and its questions deleted.", "success")
    return redirect(url_for("main.index"))


# ---------- Questions ----------
@bp.route("/question/<int:question_id>/edit", methods=["GET", "POST"])
def edit_question(question_id):
    question = get_question_or_404(question_id)

    if request.method == "POST":
        options = {letter: request.form.get(f"option_{letter.lower()}", "")
                   for letter in "ABCD"}
        try:
            get_db().update_question(
                question_id,
                request.form.get("text", ""),
                options,
                request.form.get("correct_answer", ""),
                request.form.get("explanation", ""),
            )
        except ValueError as error:
            flash(str(error), "danger")
            return render_template("edit_question.html", question=question,
                                   form=request.form)
        flash("Question updated.", "success")
        return redirect(url_for("main.view_document",
                                doc_id=question.document_id))

    return render_template("edit_question.html", question=question,
                           form=request.form)


@bp.route("/question/<int:question_id>/delete", methods=["POST"])
def delete_question(question_id):
    question = get_question_or_404(question_id)
    get_db().delete_question(question_id)
    flash("Question deleted.", "success")
    return redirect(url_for("main.view_document", doc_id=question.document_id))

    # ---------- Export ----------
@bp.route("/document/<int:doc_id>/export/<fmt>")
def export_document(doc_id, fmt):
    document = get_document_or_404(doc_id)
    if fmt not in ("docx", "csv"):
        abort(404)

    questions = get_db().get_questions(doc_id)
    if not questions:
        flash("There are no questions to export yet.", "warning")
        return redirect(url_for("main.view_document", doc_id=doc_id))

    title = os.path.splitext(document.filename)[0] or "Quiz"
    base = secure_filename(title) or "quiz"

    if fmt == "csv":
        data = questions_to_csv(questions)
        mimetype = "text/csv"
        filename = f"{base}_questions.csv"
    else:
        with_answers = request.args.get("answers") == "1"
        data = questions_to_docx(title, questions, include_answers=with_answers)
        mimetype = ("application/vnd.openxmlformats-officedocument."
                    "wordprocessingml.document")
        suffix = "quiz_with_answers" if with_answers else "quiz"
        filename = f"{base}_{suffix}.docx"

    return send_file(io.BytesIO(data), mimetype=mimetype,
                     as_attachment=True, download_name=filename)