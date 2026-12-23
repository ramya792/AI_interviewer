import re
from io import BytesIO
from pypdf import PdfReader


CONTACT_PATTERNS = [
    re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", re.I),
    re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)"),
    re.compile(r"https?://\S+", re.I),
    re.compile(r"\b(?:LinkedIn|GitHub)\s*[:\-]?\s*\S+", re.I),
]


class PDFValidationError(ValueError):
    pass


def extract_pdf(file_bytes: bytes, filename: str, max_pages: int = 15, max_chars: int = 20_000) -> tuple[str, bool]:
    if not filename.lower().endswith(".pdf"):
        raise PDFValidationError("Only PDF files are accepted.")
    if file_bytes[:5] != b"%PDF-":
        raise PDFValidationError("The upload is not a valid PDF file.")

    try:
        reader = PdfReader(BytesIO(file_bytes), strict=False)
    except Exception as exc:
        raise PDFValidationError("The PDF is corrupt or could not be parsed.") from exc
    if getattr(reader, "is_encrypted", False):
        raise PDFValidationError("Password-protected PDFs are not supported.")
    if len(reader.pages) > max_pages:
        raise PDFValidationError("The PDF must contain 15 pages or fewer.")
    if not reader.pages:
        raise PDFValidationError("The PDF contains no readable pages.")

    try:
        parts = [page.extract_text() or "" for page in reader.pages[:max_pages]]
    except Exception as exc:
        raise PDFValidationError("The PDF could not be read.") from exc
    text = "\n".join(part.strip() for part in parts if part.strip())
    if len(text.strip()) < 100:
        raise PDFValidationError("No readable resume text was found. Please upload a text-based PDF.")

    for pattern in CONTACT_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    truncated = len(text) > max_chars
    return text[:max_chars], truncated
