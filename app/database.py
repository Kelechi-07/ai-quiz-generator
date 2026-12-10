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

    # ---------- Schema (with a small automatic upgrade for older databases) ----------
    def create_tables(self):
        with self._connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    content TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL,
                    workspace_id TEXT,
                    share_token TEXT
                );
                CREATE TABLE IF NOT EXISTS questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    options TEXT NOT NULL,
                    correct_answer TEXT NOT NULL,
                    explanation TEXT,
                    source TEXT DEFAULT '',
                    FOREIGN KEY (document_id) REFERENCES documents (id)
                        ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    score INTEGER NOT NULL,
                    total INTEGER NOT NULL,
                    taken_at TEXT NOT NULL,
                    FOREIGN KEY (document_id) REFERENCES documents (id)
                        ON DELETE CASCADE
                );
            """)
            self._ensure_column(conn, "documents", "workspace_id", "TEXT")
            self._ensure_column(conn, "documents", "share_token", "TEXT")
            self._ensure_column(conn, "questions", "source", "TEXT DEFAULT ''")
            conn.executescript("""
                CREATE INDEX IF NOT EXISTS idx_documents_workspace ON documents (workspace_id);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_share ON documents (share_token);
                CREATE INDEX IF NOT EXISTS idx_attempts_document ON attempts (document_id);
            """)

    @staticmethod
    def _ensure_column(conn, table, column, ddl):
        columns = [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    # ---------- Row converters ----------
    @staticmethod
    def _to_document(row):
        return Document(row["filename"], row["content"], doc_id=row["id"],
                        uploaded_at=row["uploaded_at"],
                        workspace_id=row["workspace_id"], share_token=row["share_token"])

    @staticmethod
    def _to_question(row):
        return Question(row["document_id"], row["text"], json.loads(row["options"]),
                        row["correct_answer"], row["explanation"] or "",
                        question_id=row["id"], source=row["source"] or "")

    # ---------- Documents: CRUD ----------
    def add_document(self, document):
        uploaded_at = datetime.now().isoformat(timespec="seconds")
        with self._connection() as conn:
            cur = conn.execute(
                "INSERT INTO documents (filename, content, uploaded_at, workspace_id) "
                "VALUES (?, ?, ?, ?)",
                (document.filename, document.content, uploaded_at, document.workspace_id))
            document.id = cur.lastrowid
            document.uploaded_at = uploaded_at
        return document.id

    def get_document(self, doc_id, workspace_id=None):
        """Return a document; when workspace_id is given it must match the owner."""
        sql, params = "SELECT * FROM documents WHERE id = ?", [doc_id]
        if workspace_id is not None:
            sql += " AND workspace_id = ?"
            params.append(workspace_id)
        with self._connection() as conn:
            row = conn.execute(sql, params).fetchone()
        return self._to_document(row) if row else None

    def get_document_by_token(self, token):
        if not token:
            return None
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM documents WHERE share_token = ?",
                               (token,)).fetchone()
        return self._to_document(row) if row else None

    def list_documents(self, workspace_id):
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM documents WHERE workspace_id = ? ORDER BY id DESC",
                (workspace_id,)).fetchall()
        return [self._to_document(r) for r in rows]

    def update_document(self, doc_id, filename):
        if not filename or not filename.strip():
            raise ValueError("Filename cannot be empty.")
        with self._connection() as conn:
            cur = conn.execute("UPDATE documents SET filename = ? WHERE id = ?",
                               (filename.strip(), doc_id))
            return cur.rowcount > 0

    def set_share_token(self, doc_id, token):
        """Turn sharing on (token) or off (None)."""
        with self._connection() as conn:
            cur = conn.execute("UPDATE documents SET share_token = ? WHERE id = ?",
                               (token, doc_id))
            return cur.rowcount > 0

    def delete_document(self, doc_id):
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            return cur.rowcount > 0

    # ---------- Questions: CRUD ----------
    def add_question(self, question):
        with self._connection() as conn:
            cur = conn.execute(
                "INSERT INTO questions (document_id, text, options, correct_answer, "
                "explanation, source) VALUES (?, ?, ?, ?, ?, ?)",
                (question.document_id, question.text, json.dumps(question.options),
                 question.correct_answer, question.explanation, question.source))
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

    def update_question(self, question_id, text, options, correct_answer, explanation=""):
        existing = self.get_question(question_id)
        if existing is None:
            return False
        # Re-use Question's own validation rules
        updated = Question(existing.document_id, text, options, correct_answer,
                           explanation, source=existing.source)
        with self._connection() as conn:
            cur = conn.execute(
                "UPDATE questions SET text = ?, options = ?, correct_answer = ?, "
                "explanation = ? WHERE id = ?",
                (updated.text, json.dumps(updated.options), updated.correct_answer,
                 updated.explanation, question_id))
            return cur.rowcount > 0

    def delete_question(self, question_id):
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
            return cur.rowcount > 0

    # ---------- Practice attempts ----------
    def add_attempt(self, document_id, score, total):
        with self._connection() as conn:
            cur = conn.execute(
                "INSERT INTO attempts (document_id, score, total, taken_at) VALUES (?, ?, ?, ?)",
                (document_id, score, total, datetime.now().isoformat(timespec="seconds")))
            return cur.lastrowid

    def list_attempts(self, document_id, limit=5):
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT score, total, taken_at FROM attempts WHERE document_id = ? "
                "ORDER BY id DESC LIMIT ?", (document_id, limit)).fetchall()
        return [dict(r) for r in rows]