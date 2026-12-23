from app.services.pdf_service import extract_pdf, PDFValidationError


def test_invalid_signature_rejected():
    try:
        extract_pdf(b"not a pdf", "resume.pdf")
    except PDFValidationError as exc:
        assert "valid PDF" in str(exc)
    else:
        raise AssertionError("Invalid PDF signature should be rejected")
