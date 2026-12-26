import pytest

from app.extraction import chunk_pages, extract_pages


def test_text_extraction_and_chunk_offsets():
    pages = extract_pages(b"abcdefghij", "guide.txt")
    assert list(chunk_pages(pages, size=4, overlap=1)) == [
        {"page": 1, "position": 0, "content": "abcd"},
        {"page": 1, "position": 3, "content": "defg"},
        {"page": 1, "position": 6, "content": "ghij"},
    ]


@pytest.mark.parametrize(
    "content,filename", [(b"\xff", "bad.txt"), (b"bad", "bad.pdf"), (b"  ", "empty.txt")]
)
def test_invalid_documents(content, filename):
    with pytest.raises(ValueError):
        extract_pages(content, filename)
