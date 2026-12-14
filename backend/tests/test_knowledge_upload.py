import io

import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.security.references import REFERENCE_NOT_FOUND_DETAIL
from app.services.document_text import (
    MAX_UPLOAD_BYTES,
    DocumentParseError,
    document_type_for,
    extract_text,
)
from tests.support import Seed

UPLOAD_URL = "/api/v1/knowledge-base/upload"


def _docx_bytes(*paragraphs: str, table_rows: list[list[str]] | None = None) -> bytes:
    document = DocxDocument()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    for row in table_rows or []:
        cells = document.add_table(rows=1, cols=len(row)).rows[0].cells
        for cell, value in zip(cells, row):
            cell.text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf_bytes(text: str) -> bytes:
    """A one-page PDF whose content stream shows the given text in Helvetica."""
    stream = f"BT /F1 12 Tf 72 712 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def _upload(client: TestClient, headers: dict, filename: str, data: bytes, **form) -> object:
    return client.post(
        UPLOAD_URL,
        files={"file": (filename, data, "application/octet-stream")},
        data=form,
        headers=headers,
    )


def test_docx_upload_stores_paragraphs_and_table_cells_with_the_linked_agent(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-upload-docx")
    agent_id = seed.agent(owner["tenant_id"], "Front Desk")
    data = _docx_bytes("Open Monday to Friday.", "Closed on public holidays.", table_rows=[["Parking", "Free"]])

    response = _upload(
        client,
        Seed.headers(owner["access_token"]),
        "hours.docx",
        data,
        tags="hours, policy",
        ai_agent_id=str(agent_id),
    )

    body = response.json()
    assert response.status_code == 201
    assert body["title"] == "hours"
    assert body["document_type"] == "docx"
    assert body["tags"] == ["hours", "policy"]
    assert body["ai_agent_id"] == str(agent_id)
    stored = client.get(f"/api/v1/knowledge-base/{body['id']}", headers=Seed.headers(owner["access_token"])).json()
    assert stored["ai_agent_id"] == str(agent_id)


def test_pdf_upload_extracts_the_visible_text(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-upload-pdf")

    response = _upload(
        client, Seed.headers(owner["access_token"]), "pricing.pdf", _pdf_bytes("Consultation costs 50 dollars"),
        title="Pricing sheet",
    )

    body = response.json()
    assert response.status_code == 201
    assert body["title"] == "Pricing sheet"
    assert body["document_type"] == "pdf"
    assert body["ai_agent_id"] is None


def test_text_and_markdown_uploads_are_stored_as_utf8(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-upload-text")
    headers = Seed.headers(owner["access_token"])

    text = _upload(client, headers, "faq.txt", "Parking is free.\r\nWi-Fi is available.".encode("utf-8-sig"))
    markdown = _upload(client, headers, "notes.md", "# Greeting\nSay hello.".encode("utf-8"))

    assert text.status_code == 201 and text.json()["document_type"] == "txt"
    assert markdown.status_code == 201 and markdown.json()["document_type"] == "md"
    assert text.json()["title"] == "faq"


def test_unsupported_type_is_rejected_with_a_clear_message(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-upload-type")

    response = _upload(client, Seed.headers(owner["access_token"]), "photo.png", b"\x89PNG")

    assert response.status_code == 422
    assert "Unsupported file type" in response.json()["detail"]


@pytest.mark.parametrize(
    ("filename", "data", "message"),
    [
        ("empty.txt", b"", "empty"),
        ("latin.txt", "café".encode("latin-1"), "UTF-8"),
        ("broken.pdf", b"%PDF-1.4 not really a pdf", "PDF file could not be read"),
        ("broken.docx", b"PK not a docx", "DOCX file could not be read"),
        ("blank.docx", _docx_bytes(), "No readable text"),
        ("big.txt", b"a" * (MAX_UPLOAD_BYTES + 1), "10 MB limit"),
    ],
    ids=["empty", "not-utf8", "broken-pdf", "broken-docx", "blank-docx", "over-limit"],
)
def test_unreadable_uploads_are_rejected(client: TestClient, seed: Seed, filename, data, message) -> None:
    owner = seed.owner(f"acme-upload-bad-{filename.replace('.', '-')}")

    response = _upload(client, Seed.headers(owner["access_token"]), filename, data)

    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_a_foreign_or_unknown_agent_cannot_be_linked(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-upload-agent")
    other = seed.owner("other-upload-agent")
    foreign_agent = seed.agent(other["tenant_id"], "Their desk")

    response = _upload(
        client, Seed.headers(owner["access_token"]), "hours.txt", b"Open daily",
        ai_agent_id=str(foreign_agent),
    )

    assert response.status_code == 422
    assert response.json()["detail"] == REFERENCE_NOT_FOUND_DETAIL


def test_viewer_cannot_upload(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-upload-viewer")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-upload-viewer"))

    response = _upload(client, Seed.headers(viewer), "hours.txt", b"Open daily")

    assert response.status_code == 403


def test_encrypted_pdf_is_refused_with_guidance() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secret-password")
    buffer = io.BytesIO()
    writer.write(buffer)

    with pytest.raises(DocumentParseError, match="Password-protected"):
        extract_text("locked.pdf", buffer.getvalue())


def test_document_type_is_derived_from_the_extension() -> None:
    assert document_type_for("Handbook.PDF") == "pdf"
    assert document_type_for("notes.md") == "md"
    with pytest.raises(DocumentParseError):
        document_type_for(None)
