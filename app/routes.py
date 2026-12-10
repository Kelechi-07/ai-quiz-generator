import io
import os
import secrets
import uuid

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, send_file, session, url_for)
from werkzeug.utils import secure_filename

from app.exporter import questions_to_csv, questions_to_docx
from app.generator import GenerationError
from app.limits import RateLimitError
from app.models import Document
from app.parser import ParserError, parse_file
from app.validators import (DEFAULT_QUESTIONS, DIFFICULTIES, MAX_PASTED_CHARS,
                            MAX_QUESTIONS, MIN_QUESTIONS, QUESTION_TYPES,
                            ValidationError, validate_difficulty, validate_focus,
                            validate_pasted_text, validate_question_count,
                            validate_question_type, validate_text_length,
                            validate_title, validate_upload)

bp = Blueprint("main", __name__)


# ---------- Helpers ----------
def get_db():
    return current_app.extensions["db"]


def workspace_id():
    return session.get("wid", "")


def client_ip():
    return request.remote_addr or "unknown"


def get_document_or_404(doc_id):
    document = get_db().get_document(doc_id, workspace_id())
    if document is None:
        abort(404)
    return document


def get_question_or_404(question_id):
    question = get_db().get_question(question_id)
    if question is None or get_db().get_document(question.document_id, workspace_id()) is None:
        abort(404)
    return question


def form_options():
    """Read and validate the generation options sent by a form."""
    return {
        "count": validate_question_count(request.form.get("count")),
        "difficulty": validate_difficulty(request.form.get("difficulty")),
        "qtype": validate_question_type(request.form.get("qtype")),
        "focus": validate_focus(request.form.get("focus")),
    }


def generate_and_store(document, options, replace=False):
    """Ask the AI for questions and save them. Returns True on success."""
    try:
        current_app.extensions["limits"].check(workspace_id(), client_ip())
        generator = current_app.config["GENERATOR_FACTORY"]()
        questions = generator.generate(
            document.id, document.content, options["count"],
            difficulty=options["difficulty"], qtype=options["qtype"],
            focus=options["focus"])
    except RateLimitError as error:
        flash(str(error), "warning")
        return False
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


def study_payload(questions):
    return [{"id": q.id, "text": q.text, "options": q.options, "answer": q.correct_answer,
             "explanation": q.explanation, "source": q.source} for q in questions]


def page_context():
    return {"default_count": DEFAULT_QUESTIONS, "min_q": MIN_QUESTIONS, "max_q": MAX_QUESTIONS,
            "difficulties": DIFFICULTIES, "question_types": QUESTION_TYPES,
            "max_pasted": MAX_PASTED_CHARS}


# ---------- Home and upload ----------
@bp.route("/")
def index():
    return render_template("index.html", documents=get_db().list_documents(workspace_id()),
                           **page_context())


@bp.route("/upload", methods=["POST"])
def upload():
    file = request.files.get("file")
    pasted = (request.form.get("pasted_text") or "").strip()

    try:
        options = form_options()
        if file is not None and file.filename:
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
            name = safe_name
        elif pasted:
            text = validate_text_length(validate_pasted_text(pasted))
            name = validate_title(request.form.get("title"))
        else:
            raise ValidationError("Choose a file or paste your notes first.")

        document = Document(name, text, workspace_id=workspace_id())
        get_db().add_document(document)
    except (ValidationError, ParserError) as error:
        flash(str(error), "danger")
        return redirect(url_for("main.index"))

    generate_and_store(document, options)
    return redirect(url_for("main.view_document", doc_id=document.id))


# ---------- Documents ----------
@bp.route("/document/<int:doc_id>")
def view_document(doc_id):
    document = get_document_or_404(doc_id)
    attempts = get_db().list_attempts(doc_id)
    share_url = (url_for("main.shared_quiz", token=document.share_token, _external=True)
                 if document.share_token else "")
    return render_template(
        "document.html", document=document, questions=get_db().get_questions(doc_id),
        attempts=attempts, best=max((a["score"] / a["total"] for a in attempts if a["total"]), default=None),
        share_url=share_url, **page_context())


@bp.route("/document/<int:doc_id>/generate", methods=["POST"])
def generate(doc_id):
    document = get_document_or_404(doc_id)
    try:
        options = form_options()
    except ValidationError as error:
        flash(str(error), "danger")
    else:
        generate_and_store(document, options, replace=request.form.get("replace") == "1")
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


@bp.route("/document/<int:doc_id>/share", methods=["POST"])
def share_document(doc_id):
    document = get_document_or_404(doc_id)
    if request.form.get("action") == "stop":
        get_db().set_share_token(doc_id, None)
        flash("Sharing stopped. The old link no longer works.", "success")
    elif not document.share_token:
        get_db().set_share_token(doc_id, secrets.token_urlsafe(9))
        flash("Share link created.", "success")
    return redirect(url_for("main.view_document", doc_id=doc_id))


# ---------- Study modes (practice and flashcards) ----------
def render_study(document, questions, shared):
    mode = "flashcards" if request.args.get("mode") == "flashcards" else "practice"
    return render_template(
        "study.html", document=document, questions=study_payload(questions), mode=mode,
        shared=shared,
        save_url="" if shared else url_for("main.save_attempt", doc_id=document.id),
        back_url=("" if shared else url_for("main.view_document", doc_id=document.id)))


@bp.route("/document/<int:doc_id>/study")
def study(doc_id):
    document = get_document_or_404(doc_id)
    questions = get_db().get_questions(doc_id)
    if not questions:
        flash("Generate some questions first, then you can study them.", "warning")
        return redirect(url_for("main.view_document", doc_id=doc_id))
    return render_study(document, questions, shared=False)


@bp.route("/s/<token>")
def shared_quiz(token):
    document = get_db().get_document_by_token(token)
    if document is None:
        abort(404)
    questions = get_db().get_questions(document.id)
    if not questions:
        abort(404)
    return render_study(document, questions, shared=True)


@bp.route("/document/<int:doc_id>/attempts", methods=["POST"])
def save_attempt(doc_id):
    get_document_or_404(doc_id)
    data = request.get_json(silent=True) or {}
    score, total = data.get("score"), data.get("total")
    valid = (isinstance(score, int) and isinstance(total, int)
             and not isinstance(score, bool) and not isinstance(total, bool)
             and 0 <= score <= total <= 100 and total > 0)
    if not valid:
        return jsonify(ok=False, error="Invalid score."), 400
    get_db().add_attempt(doc_id, score, total)
    return jsonify(ok=True)


# ---------- Questions ----------
@bp.route("/question/<int:question_id>/edit", methods=["GET", "POST"])
def edit_question(question_id):
    question = get_question_or_404(question_id)

    if request.method == "POST":
        options = {letter: request.form.get(f"option_{letter.lower()}", "")
                   for letter in question.options}
        try:
            get_db().update_question(
                question_id, request.form.get("text", ""), options,
                request.form.get("correct_answer", ""), request.form.get("explanation", ""))
        except ValueError as error:
            flash(str(error), "danger")
            return render_template("edit_question.html", question=question, form=request.form)
        flash("Question updated.", "success")
        return redirect(url_for("main.view_document", doc_id=question.document_id))

    return render_template("edit_question.html", question=question, form=request.form)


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