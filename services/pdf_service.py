"""Compatibility imports for callers of the original PDF API."""
from services.document_service import DocumentOpenError as PdfOpenError, DocumentService as PdfService

__all__ = ["PdfOpenError", "PdfService"]
