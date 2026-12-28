"""Text comes out of a real PDF, read by the installed pypdf.

Generation reads designs' PDFs. The parser answers None for anything it cannot
read, so a pypdf release that changed what we call would otherwise only show as
designs with less in them.
"""

import pytest

from src.core.generation.utils.file_content_parser import FileContentParser


def _pdf(*pages: str) -> bytes:
    """A minimal PDF with one line of text on each page."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects += [
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
    return (out + f"startxref\n{xref}\n%%EOF\n").encode()


@pytest.fixture
def read(tmp_path):
    def _read(content: bytes):
        path = tmp_path / "manual.pdf"
        path.write_bytes(content)
        return FileContentParser()._extract_pdf_text(path)

    return _read


def test_the_text_of_every_page_is_read(read):
    text = read(_pdf("Bill of materials", "Assembly steps"))
    assert text.split("\n\n") == ["Bill of materials", "Assembly steps"]


def test_a_damaged_pdf_is_skipped_rather_than_fatal(read):
    assert read(b"%PDF-1.4\nnot really a PDF") is None
