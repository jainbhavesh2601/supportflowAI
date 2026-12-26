import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.extraction import chunk_pages, extract_pages


def test_text_extraction_and_chunk_offsets():
    pages = extract_pages(b"abcdefghij", "guide.txt")
    assert list(chunk_pages(pages, size=4, overlap=1)) == [
        {"page": 1, "position": 0, "content": "abcd"},
        {"page": 1, "position": 3, "content": "defg"},
        {"page": 1, "position": 6, "content": "ghij"},
    ]


def test_pdf_text_extraction():
    from io import BytesIO

    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 100 Td (Hello support) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    assert "Hello support" in extract_pages(output.getvalue(), "guide.pdf")[0]


@pytest.mark.parametrize(
    "content,filename", [(b"\xff", "bad.txt"), (b"bad", "bad.pdf"), (b"  ", "empty.txt")]
)
def test_invalid_documents(content, filename):
    with pytest.raises(ValueError):
        extract_pages(content, filename)
