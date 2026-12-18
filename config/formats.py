"""Format is derived from the path so older catalogs need no migration."""

BOOK_EXTENSIONS = (".pdf", ".epub")


def book_format(path):
    return "epub" if str(path).lower().endswith(".epub") else "pdf"
