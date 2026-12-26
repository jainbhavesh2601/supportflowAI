"""Extract bounded text and retain source page and character offset."""

from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 100
MAX_CHARACTERS = 1_000_000


def extract_pages(content: bytes, filename: str) -> list[str]:
    if not content or len(content) > MAX_BYTES:
        raise ValueError("File is empty or exceeds the size limit")
    if filename.lower().endswith(".pdf"):
        try:
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
                raise ValueError("Encrypted or oversized PDF")
            pages = [page.extract_text() or "" for page in reader.pages]
        except (PdfReadError, ValueError, OSError, EOFError) as exc:
            raise ValueError("Unable to extract PDF") from exc
    elif filename.lower().endswith(".txt"):
        try:
            pages = [content.decode("utf-8")]
        except UnicodeDecodeError as exc:
            raise ValueError("Text files must be UTF-8") from exc
    else:
        raise ValueError("Only PDF and text files are supported")
    if sum(map(len, pages)) > MAX_CHARACTERS or not any(page.strip() for page in pages):
        raise ValueError("Document is empty or exceeds the text limit")
    return pages


def chunk_pages(pages: list[str], size: int = 1000, overlap: int = 150):
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("Invalid chunk size or overlap")
    for page_number, page in enumerate(pages, start=1):
        for position in range(0, len(page), size - overlap):
            content = page[position : position + size]
            if content.strip():
                yield {"page": page_number, "position": position, "content": content}
            if position + size >= len(page):
                break
