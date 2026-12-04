"""Security boundaries for untrusted local document input."""

from unmess.security.pdf_inspection import (
    PDFInspection,
    PDFInspectionError,
    PDFLimits,
    inspect_pdf,
)

__all__ = ["PDFInspection", "PDFInspectionError", "PDFLimits", "inspect_pdf"]
