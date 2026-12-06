import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from app.models import Document, Question


class DatabaseError(Exception):
    """Raised when a database operation fails."""


class DatabaseManager:
    """Handles all SQLite storage and CRUD operations."""

    def __init__(self, db_path="quiz.db"):
        self.db_path = db_path
        self.create_tables()

    @contextmanager
    def _connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except sqlite3.Error as e:
            conn.rollback()
            raise DatabaseError(f"Database error: {e}") from e
        finally:
            conn.close()

    def create_tables(self):
        with self._connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    content TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    options TEXT NOT NULL,
                    correct_answer TEXT NOT NULL,
                    explanation TEXT,
                    FOREIGN KEY (document_id) REFERENCES documents (id)
                        ON DELETE CASCADE
                );
            """)

    # ---------- Row converters ----------
    @staticmethod
    def _to_document(row):
        return Document(row["filename"], row["content"],
                        doc_id=row["id"], uploaded_at=row["uploaded_at"])

    @staticmethod
    def _to_question(row):
        return Question(row["document_id"], row["text"],
                        json.loads(row["options"]), row["correct_answer"],
                        row["explanation"] or "", question_id=row["id"])

    # ---------- Documents: CRUD ----------
    def add_document(self, document):
        uploaded_at = datetime.now().isoformat(timespec="seconds")
        with self._connection() as conn:
            cur = conn.execute(
                "INSERT INTO documents (filename, content, uploaded_at) "
                "VALUES (?, ?, ?)",
                (document.filename, document.content, uploaded_at))
            document.id = cur.lastrowid
            document.uploaded_at = uploaded_at
        return document.id

    def get_document(self, doc_id):
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM documents WHERE id = ?",
                               (doc_id,)).fetchone()
        return self._to_document(row) if row else None

    def list_documents(self):
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM documents ORDER BY id DESC").fetchall()
        return [self._to_document(r) for r in rows]

    def update_document(self, doc_id, filename):
        if not filename or not filename.strip():
            raise ValueError("Filename cannot be empty.")
        with self._connection() as conn:
            cur = conn.execute("UPDATE documents SET filename = ? WHERE id = ?",
                               (filename.strip(), doc_id))
            return cur.rowcount > 0

    def delete_document(self, doc_id):
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            return cur.rowcount > 0

    # ---------- Questions: CRUD ----------
    def add_question(self, question):
        with self._connection() as conn:
            cur = conn.execute(
                "INSERT INTO questions (document_id, text, options, "
                "correct_answer, explanation) VALUES (?, ?, ?, ?, ?)",
                (question.document_id, question.text,
                 json.dumps(question.options), question.correct_answer,
                 question.explanation))
            question.id = cur.lastrowid
        return question.id

    def add_questions(self, questions):
        return [self.add_question(q) for q in questions]

    def get_question(self, question_id):
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM questions WHERE id = ?",
                               (question_id,)).fetchone()
        return self._to_question(row) if row else None

    def get_questions(self, document_id):
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM questions WHERE document_id = ? ORDER BY id",
                (document_id,)).fetchall()
        return [self._to_question(r) for r in rows]

    def update_question(self, question_id, text, options, correct_answer,
                        explanation=""):
        existing = self.get_question(question_id)
        if existing is None:
            return False
        # Re-use Question's own validation rules
        updated = Question(existing.document_id, text, options,
                           correct_answer, explanation)
        with self._connection() as conn:
            cur = conn.execute(
                "UPDATE questions SET text = ?, options = ?, "
                "correct_answer = ?, explanation = ? WHERE id = ?",
                (updated.text, json.dumps(updated.options),
                 updated.correct_answer, updated.explanation, question_id))
            return cur.rowcount > 0

    def delete_question(self, question_id):
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM questions WHERE id = ?",
                               (question_id,))
            return cur.rowcount > 0