"""Bounded, local parsing of TXT/JSON/PDF/DOCX guideline files."""
import hashlib
import json
import re
import shutil
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from pypdf import PdfReader
from docx import Document as DocxDocument
from docx.text.paragraph import Paragraph
from docx.table import Table
from fastapi import HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from app.config import settings
from app.database.models import Guideline
from app.schemas.extraction import FieldSchema
from app.services.storage import storage_service

MAX_GUIDELINE_BYTES = min(settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024, 30 * 1024 * 1024)
SUPPORTED = {".pdf", ".docx", ".txt", ".json"}


def _docx_content(path: Path):
    archive_names = set()
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > 5000 or sum(i.file_size for i in infos) > 100 * 1024 * 1024:
            raise ValueError("DOCX archive exceeds safe expansion limits")
        for info in infos:
            archive_names.add(info.filename)
            target = PurePosixPath(info.filename)
            if target.is_absolute() or ".." in target.parts or "vbaProject.bin" in target.name:
                raise ValueError("Unsafe or macro-enabled DOCX content")
            if target.suffix.lower() in {".xml", ".rels"}:
                data = archive.read(info)
                if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
                    raise ValueError("DOCX external entity declarations are not accepted")
    doc = DocxDocument(str(path))
    parts, locations = [], []
    paragraph_index = table_index = 0
    for element in doc.element.body.iterchildren():
        if element.tag.endswith("}p"):
            paragraph_index += 1
            paragraph = Paragraph(element, doc)
            if paragraph.text.strip():
                parts.append(paragraph.text)
                locations.append({"kind": "paragraph", "index": paragraph_index})
        elif element.tag.endswith("}tbl"):
            table_index += 1
            table = Table(element, doc)
            parts.append(f"[Table {table_index}]")
            for row_index, row in enumerate(table.rows, 1):
                cells = [re.sub(r"\s+", " ", cell.text).strip() for cell in row.cells]
                parts.append(" | ".join(cells))
                locations.append({"kind": "table_row", "table": table_index, "row": row_index,
                                  "cells": cells})
    warnings = []
    if doc.inline_shapes or any("word/media/" in name for name in archive_names):
        warnings.append("DOCX contains embedded images; image text was not OCR processed")
    for feature, warning in (("word/footnotes.xml", "DOCX footnotes are not extracted"),
                             ("word/endnotes.xml", "DOCX endnotes are not extracted"),
                             ("word/comments.xml", "DOCX comments are not extracted")):
        if feature in archive_names:
            warnings.append(warning)
    return "\n".join(parts), locations, warnings


def _pdf_content(path: Path, project, guideline_id: uuid.UUID):
    reader = PdfReader(str(path), strict=True)
    if reader.is_encrypted or len(reader.pages) == 0 or len(reader.pages) > 200:
        raise ValueError("Encrypted, empty or over-limit PDF")
    pages, warnings = [], []
    for index, page in enumerate(reader.pages, 1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
            warnings.append(f"PDF page {index}: text extraction failed")
        pages.append({"page": index, "text": text})
    empty = [p["page"] for p in pages if not p["text"].strip()]
    if empty:
        from app.services.document_renderer import document_renderer
        from app.services.ocr.contract import RecognitionRequest
        from app.services.ocr.recognition_service import recognition_service
        language_aliases = {"french": "fr", "français": "fr", "spanish": "es", "español": "es",
                            "italian": "it", "italiano": "it"}
        language = next((language_aliases.get(str(lang).strip().lower(), str(lang)[:2].lower())
                         for lang in (project.languages or [])
                         if language_aliases.get(str(lang).strip().lower(), str(lang)[:2].lower()) in {"fr", "es", "it"}), None)
        if language:
            temporary_relative = f"temp/guideline-{guideline_id}.pdf"
            temporary = storage_service.root / temporary_relative
            temporary.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, temporary)
            rendered = None
            try:
                rendered = document_renderer.render_document(guideline_id, temporary_relative)
                rendered_by_number = {x["page_number"]: x for x in rendered}
                for page_number in empty[:20]:
                    image = rendered_by_number.get(page_number)
                    if not image:
                        continue
                    try:
                        result = recognition_service.recognize(RecognitionRequest(
                            image_path=storage_service.get_file_path(image["image_path"]),
                            language=language, text_mode="printed"))
                        pages[page_number - 1]["text"] = result.text
                        pages[page_number - 1]["ocr_fallback"] = bool(result.text)
                        if not result.text:
                            warnings.append(f"PDF page {page_number}: local OCR returned no text")
                    except Exception:
                        warnings.append(f"PDF page {page_number}: local OCR failed")
                if len(empty) > 20:
                    warnings.append("OCR fallback limited to 20 scanned pages")
            finally:
                temporary.unlink(missing_ok=True)
                if rendered is not None:
                    shutil.rmtree(storage_service.root / "pages" / str(guideline_id), ignore_errors=True)
        else:
            warnings.append("Scanned pages need OCR, but project languages contain no supported fr/es/it code")
    # Cap parser-produced prompt material while retaining the original upload.
    total_chars = sum(len(p["text"]) for p in pages)
    if total_chars > 2_000_000:
        warnings.append("Extracted PDF text exceeded 2,000,000 characters and was truncated for processing")
        remaining = 2_000_000
        for page in pages:
            page["text"] = page["text"][:remaining]
            remaining -= len(page["text"])
            if remaining <= 0: break
    text = "\n".join(f"[Page {p['page']}]\n{p['text']}" for p in pages)
    metadata = [{"page": p["page"], "text_chars": len(p["text"]),
                 "source": "ocr" if p.get("ocr_fallback") else "digital_text"} for p in pages]
    if not text.strip():
        warnings.append("PDF contains no extractable text")
    return text, metadata, warnings


async def ingest_guideline(db, project, title: str, upload: UploadFile):
    filename = Path((upload.filename or "").replace("\\", "/")).name
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        await upload.close()
        raise HTTPException(415, "Guideline format must be PDF, DOCX, TXT or JSON")
    guideline_id = uuid.uuid4()
    directory = storage_service.root / "guidelines" / str(project.id)
    directory.mkdir(parents=True, exist_ok=True)
    stored = directory / f"{guideline_id}{ext}"
    size = 0
    digest = hashlib.sha256()
    try:
        with stored.open("wb") as target:
            while chunk := await upload.read(512 * 1024):
                size += len(chunk)
                if size > MAX_GUIDELINE_BYTES:
                    raise HTTPException(413, "Guideline exceeds 30 MB size limit")
                digest.update(chunk); target.write(chunk)
        if not size:
            raise HTTPException(400, "Guideline upload is empty")
        warnings, locations, parsed_rules = [], [], {}
        if ext == ".txt":
            content = stored.read_text(encoding="utf-8-sig")
            if len(content) > 2_000_000:
                content = content[:2_000_000]
                warnings.append("Text exceeded 2,000,000 characters and was truncated for processing")
            locations = [{"kind": "text"}]
        elif ext == ".json":
            parsed_rules = json.loads(stored.read_text(encoding="utf-8-sig"))
            parsed_rules = FieldSchema.model_validate(parsed_rules).model_dump(mode="json")
            content = json.dumps(parsed_rules, ensure_ascii=False, indent=2)
            locations = [{"kind": "json_schema"}]
        elif ext == ".docx":
            content, locations, warnings = await run_in_threadpool(_docx_content, stored)
            if len(content) > 2_000_000:
                content = content[:2_000_000]
                warnings.append("DOCX text exceeded 2,000,000 characters and was truncated for processing")
        else:
            content, locations, warnings = await run_in_threadpool(_pdf_content, stored, project, guideline_id)
        version = (db.query(Guideline.version).filter(Guideline.project_id == project.id,
                                                      Guideline.title == title).order_by(Guideline.version.desc()).first())
        version = (version[0] if version else 0) + 1
        db.query(Guideline).filter(Guideline.project_id == project.id, Guideline.title == title).update({"is_active": False})
        row = Guideline(id=guideline_id, project_id=project.id, title=title, original_filename=filename,
                        storage_path=stored.relative_to(storage_service.root).as_posix(), guideline_text=content,
                        parsed_rules=parsed_rules, version=version, is_active=True, checksum_sha256=digest.hexdigest(),
                        source_metadata={"extension": ext, "bytes": size, "locations": locations,
                                         "warnings": warnings})
        db.add(row); db.flush()
        return row
    except HTTPException:
        stored.unlink(missing_ok=True)
        raise
    except Exception as exc:
        stored.unlink(missing_ok=True)
        raise HTTPException(422, f"Guideline parsing failed: {str(exc)[:300]}") from exc
    finally:
        await upload.close()
