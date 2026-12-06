from __future__ import annotations

from pathlib import Path

from lvtest.errors import LvtestError

TEXT_SUFFIXES = {".md", ".markdown", ".txt"}
HINT = "The resume must be a pdf/docx/md file that contains text. Convert a scanned copy to md and retry."


def _unreadable(path: Path, why: str) -> LvtestError:
    return LvtestError("resume_unreadable", f"{why} ({path.name}). {HINT}", path=str(path))


def _from_pdf(path: Path) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            raise _unreadable(path, "the PDF is encrypted")
        pages = [page.extract_text() or "" for page in reader.pages]
    except PdfReadError as e:
        raise _unreadable(path, f"cannot read the PDF: {e}") from e
    return "\n\n".join(p.strip() for p in pages if p.strip())


def _from_docx(path: Path) -> str:
    import docx

    try:
        document = docx.Document(str(path))
    except Exception as e:  # Parser boundary: docx/lxml/zipfile can raise various exceptions
        raise _unreadable(path, f"cannot read the DOCX: {e}") from e
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def extract_text(path: Path) -> str:
    path = Path(path)
    if not path.is_file():
        raise _unreadable(path, "file not found")
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        text = path.read_text(encoding="utf-8", errors="replace")
    elif suffix == ".pdf":
        text = _from_pdf(path)
    elif suffix == ".docx":
        text = _from_docx(path)
    else:
        raise _unreadable(path, f"unsupported extension '{suffix}'")
    if not text.strip():
        raise _unreadable(path, "no text could be extracted (scanned copy?)")
    return text.strip()
