import io
from pathlib import Path

import pymupdf as fitz
import pytest
from PIL import Image
from docx import Document
from pptx import Presentation

from src.pdf_analyzer import IntelligentPDFAnalyzer
from src.runtime_store import RuntimeStore


def pdf_bytes(pages=6, toc=None, image=False):
    with fitz.open() as pdf:
        for index in range(pages):
            page = pdf.new_page()
            page.insert_text((72, 72), f"Page {index + 1} contains unique study material.")
            if image and index == 0:
                output = io.BytesIO()
                Image.new("RGB", (200, 200), "blue").save(output, format="PNG")
                page.insert_image(fitz.Rect(72, 120, 272, 320), stream=output.getvalue())
        if toc:
            pdf.set_toc(toc)
        return pdf.tobytes()


def test_pdf_pages_images_and_episode_sections(tmp_path):
    path = tmp_path / "sample.pdf"
    path.write_bytes(pdf_bytes(image=True))
    analysis = IntelligentPDFAnalyzer().analyze(path)
    assert analysis.total_pages == 6
    assert "Page 6 contains" in analysis.pages[-1].text
    assert len(analysis.pages[0].visual_elements) == 1
    assert "image:" not in analysis.pages[0].text
    assert [(s.start_page, s.end_page) for s in analysis.sections] == [(1, 4), (5, 6)]


def test_nested_bookmarks_cover_full_chapters_and_front_matter(tmp_path):
    path = tmp_path / "chapters.pdf"
    path.write_bytes(pdf_bytes(toc=[[1, "Chapter One", 2], [2, "Nested Topic", 3], [1, "Chapter Two", 5]]))
    sections = IntelligentPDFAnalyzer().analyze(path).sections
    assert [(s.title, s.start_page, s.end_page) for s in sections] == [
        ("Front Matter", 1, 1), ("Chapter One", 2, 4), ("Chapter Two", 5, 6)]


def test_single_bookmark_is_used(tmp_path):
    path = tmp_path / "one.pdf"
    path.write_bytes(pdf_bytes(toc=[[1, "Whole Book", 1]]))
    assert IntelligentPDFAnalyzer().analyze(path).sections[0].title == "Whole Book"


@pytest.mark.parametrize("extension", ["txt", "docx", "pptx", "pdf"])
def test_upload_supported_formats_and_restore(client, extension):
    output = io.BytesIO()
    if extension == "pdf":
        output.write(pdf_bytes())
    elif extension == "txt":
        output.write(b"A useful study document.")
    elif extension == "docx":
        doc = Document()
        doc.add_paragraph("A useful study document.")
        doc.save(output)
    else:
        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        slide.shapes.title.text = "A useful study document."
        presentation.save(output)
    output.seek(0)
    response = client.post("/api/upload", data={"file": (output, f"sample.{extension}")})
    assert response.status_code == 200, response.json
    data = response.json
    assert data["total_words"] > 0
    restored = client.get(f"/api/documents/{data['doc_id']}")
    assert restored.json["text"] == data["text"]
    assert "file_path" not in restored.json
    assert len(client.get("/api/documents").json["documents"]) == 1


def test_document_session_isolation(client, web):
    response = client.post("/api/upload", data={"file": (io.BytesIO(b"Private notes"), "notes.txt")})
    other = web.app.test_client()
    assert other.get(f"/api/documents/{response.json['doc_id']}").status_code == 404
    assert other.get("/api/documents").json == {"documents": []}


def test_invalid_uploads_and_scanned_pdf(client):
    assert client.post("/api/upload").status_code == 400
    assert client.post("/api/upload", data={"file": (io.BytesIO(b"bad"), "bad.exe")}).status_code == 400
    assert client.post("/api/upload", data={"file": (io.BytesIO(b"broken"), "bad.pdf")}).status_code == 400
    with fitz.open() as pdf:
        pdf.new_page()
        response = client.post("/api/upload", data={"file": (io.BytesIO(pdf.tobytes()), "scan.pdf")})
    assert response.status_code == 400
    assert "OCR" in response.json["error"]


def test_store_survives_reopening_and_checks_owner(tmp_path):
    path = tmp_path / "store.sqlite3"
    RuntimeStore(path).put("document", "a", "owner", {"text": "saved"})
    assert RuntimeStore(path).get("document", "a", "owner") == {"text": "saved"}
    assert RuntimeStore(path).get("document", "a", "other") is None


def test_cleanup_does_not_delete_unregistered_files(web, tmp_path):
    unrelated = tmp_path / "unrelated.pdf"
    unrelated.write_bytes(b"keep")
    old = tmp_path / "old.mp3"
    old.write_bytes(b"expired")
    web.store.put("job", "old", "owner", {"status": "completed", "file_path": str(old)}, created=1)
    # Only registered files under the configured data root can be removed.
    original_root = web.DATA_DIR
    web.DATA_DIR = tmp_path
    try:
        web.cleanup_old_files()
    finally:
        web.DATA_DIR = original_root
    assert unrelated.read_bytes() == b"keep"
    assert not old.exists()
    assert web.store.get("job", "old", "owner") is None


def test_home_template_contains_new_controls(client):
    response = client.get("/")
    assert response.status_code == 200
    for control in (b'reading-scope', b'section-select', b'describe-diagrams-btn', b'saved-document-select',
                    b'document-loading', b'document-loading-message'):
        assert control in response.data
    assert b'Loading the full document. This may take a while...' in response.data
    assert b'js/main.js?v=6.5' in response.data
