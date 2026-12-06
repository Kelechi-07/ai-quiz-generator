import os
import re
from abc import ABC, abstractmethod

from docx import Document as DocxDocument
from pypdf import PdfReader


class ParserError(Exception):
    """Base class for every file-reading problem."""


class UnsupportedFileTypeError(ParserError):
    """Raised when the file type is not PDF, DOCX or TXT."""


class EmptyDocumentError(ParserError):
    """Raised when no readable text can be found in a file."""


class BaseParser(ABC):
    """Parent class: each file type only has to implement extract_text()."""

    @abstractmethod
    def extract_text(self, path):
        """Return the raw text inside the file."""

    def parse(self, path):
        if not os.path.isfile(path):
            raise ParserError("File not found.")
        try:
            raw = self.extract_text(path)
        except ParserError:
            raise
        except Exception as e:
            raise ParserError(f"Could not read this file: {e}") from e

        text = self.clean(raw)
        if not text:
            raise EmptyDocumentError(
                "No readable text found. Scanned or image-only files "
                "are not supported.")
        return text

    @staticmethod
    def clean(text):
        lines = [line.strip() for line in text.replace("\r", "").split("\n")]
        text = "\n".join(lines)
        return re.sub(r"\n{3,}", "\n\n", text).strip()


class TxtParser(BaseParser):
    def extract_text(self, path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except UnicodeDecodeError:
            with open(path, "r", encoding="latin-1") as f:
                return f.read()


class PdfParser(BaseParser):
    def extract_text(self, path):
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ParserError("This PDF is password-protected.")
        return "\n".join((page.extract_text() or "") for page in reader.pages)


class DocxParser(BaseParser):
    def extract_text(self, path):
        doc = DocxDocument(path)
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts)


PARSERS = {
    ".txt": TxtParser,
    ".pdf": PdfParser,
    ".docx": DocxParser,
}


def get_parser(filename):
    """Pick the right parser class from the file extension."""
    extension = os.path.splitext(filename)[1].lower()
    parser_class = PARSERS.get(extension)
    if parser_class is None:
        raise UnsupportedFileTypeError(
            "Unsupported file type. Please upload a PDF, DOCX or TXT file.")
    return parser_class()


def parse_file(path):
    """Read any supported file and return clean text."""
    return get_parser(path).parse(path)


def chunk_text(text, max_chars=6000):
    """Split long text into paragraph-based chunks the AI can handle."""
    chunks, current = [], ""
    for paragraph in text.split("\n"):
        while len(paragraph) > max_chars:  # one enormous paragraph
            if current:
                chunks.append(current.strip())
                current = ""
            chunks.append(paragraph[:max_chars])
            paragraph = paragraph[max_chars:]
        if len(current) + len(paragraph) + 1 > max_chars and current:
            chunks.append(current.strip())
            current = ""
        current += paragraph + "\n"
    if current.strip():
        chunks.append(current.strip())
    return chunks