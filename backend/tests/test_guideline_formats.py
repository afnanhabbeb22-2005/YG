import asyncio
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from docx import Document as DocxDocument
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from starlette.datastructures import UploadFile
from fastapi import HTTPException
from app.database.connection import engine
from app.database.models import Project
from app.services.extraction.guideline_ingestion import _pdf_content, _docx_content, ingest_guideline
from app.services.storage import storage_service
import app.services.extraction.guideline_ingestion as ingestion

def _digital_pdf(path: Path):
    writer = PdfWriter(); page = writer.add_blank_page(width=612, height=792)
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject, TextStringObject
    font_dictionary = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    font = writer._add_object(font_dictionary)
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject(); stream.set_data(b"BT /F1 14 Tf 72 720 Td (Digital guideline: preserve exact dates) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    with path.open("wb") as target: writer.write(target)

def test_digital_pdf_docx_and_json_guideline_runtime(tmp_path):
    connection = engine.connect(); outer = connection.begin()
    from sqlalchemy.orm import Session
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    project = Project(name=f"guideline-fixture-{uuid4()}", languages=["fr"])
    db.add(project); db.commit()
    created_paths = []
    try:
        pdf = tmp_path / "digital.pdf"; _digital_pdf(pdf)
        text, metadata, warnings = _pdf_content(pdf, project, uuid4())
        assert "preserve exact dates" in text and metadata[0]["source"] == "digital_text" and not warnings

        docx = DocxDocument(); docx.add_paragraph("Keep the spelling as written.")
        table = docx.add_table(rows=1, cols=2); table.cell(0, 0).text = "Date"; table.cell(0, 1).text = "Do not infer"
        content = BytesIO(); docx.save(content); content.seek(0)
        row = asyncio.run(ingest_guideline(db, project, "DOCX sample", UploadFile(file=content, filename="guide.docx")))
        created_paths.append(storage_service.get_file_path(row.storage_path))
        assert "Keep the spelling as written." in row.guideline_text and "Date | Do not infer" in row.guideline_text

        schema = {"schema_version": 1, "instructions": "Extract only supported facts", "fields": [
            {"field_id": "date", "display_name": "Date", "data_type": "date", "required": False,
             "constraints": {}, "fields": [], "items": None}]}
        data = BytesIO(__import__("json").dumps(schema).encode())
        json_row = asyncio.run(ingest_guideline(db, project, "JSON sample", UploadFile(file=data, filename="guide.json")))
        created_paths.append(storage_service.get_file_path(json_row.storage_path))
        assert json_row.parsed_rules["fields"][0]["field_id"] == "date"
    finally:
        db.rollback()
        for path in created_paths: path.unlink(missing_ok=True)
        db.close(); outer.rollback(); connection.close()

def test_scanned_pdf_guideline_uses_existing_local_ocr(tmp_path):
    image = Image.new("RGB", (1600, 400), "white")
    draw = ImageDraw.Draw(image)
    draw.text((60, 120), "GUIDELINE DATE", fill="black", font=ImageFont.truetype("arial.ttf", 96))
    pdf = tmp_path / "scanned.pdf"; image.save(pdf, "PDF", resolution=200)
    project = Project(name="synthetic scan", languages=["fr"])
    text, metadata, warnings = _pdf_content(pdf, project, uuid4())
    assert text.strip(), warnings
    assert metadata[0]["source"] == "ocr"

def test_guideline_upload_limit_safe_filename_and_parse_errors(monkeypatch):
    connection = engine.connect(); outer = connection.begin()
    from sqlalchemy.orm import Session
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    project = Project(name=f"upload-fixture-{uuid4()}", languages=["fr"]); db.add(project); db.commit()
    monkeypatch.setattr(ingestion, "MAX_GUIDELINE_BYTES", 4)
    try:
        with __import__("pytest").raises(HTTPException) as too_large:
            asyncio.run(ingestion.ingest_guideline(db, project, "large", UploadFile(file=BytesIO(b"12345"), filename="..\\..\\safe.txt")))
        assert too_large.value.status_code == 413
        monkeypatch.setattr(ingestion, "MAX_GUIDELINE_BYTES", 1024)
        with __import__("pytest").raises(HTTPException) as invalid:
            asyncio.run(ingestion.ingest_guideline(db, project, "bad-json", UploadFile(file=BytesIO(b"{"), filename="bad.json")))
        assert invalid.value.status_code == 422 and "parsing failed" in invalid.value.detail.lower()
        row = asyncio.run(ingestion.ingest_guideline(db, project, "safe", UploadFile(file=BytesIO(b"local rules"), filename="..\\..\\safe.txt")))
        assert row.original_filename == "safe.txt" and ".." not in row.storage_path.split("/")
        storage_service.get_file_path(row.storage_path).unlink(missing_ok=True)
    finally:
        db.rollback(); db.close(); outer.rollback(); connection.close()
