from pathlib import Path
import zipfile
import pytest
from docx import Document
from app.services.extraction.guideline_ingestion import _docx_content


def test_docx_guideline_preserves_paragraphs_and_table_rows(tmp_path: Path):
    path = tmp_path / "guide.docx"
    doc = Document()
    doc.add_paragraph("Transcribe each value exactly as recorded.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Field"
    table.cell(0, 1).text = "Requirement"
    table.cell(1, 0).text = "date"
    table.cell(1, 1).text = "Keep uncertain dates unresolved"
    doc.save(path)
    text, locations, warnings = _docx_content(path)
    assert "Transcribe each value exactly as recorded." in text
    assert "Field | Requirement" in text
    assert "date | Keep uncertain dates unresolved" in text
    assert any(location["kind"] == "table_row" for location in locations)
    assert warnings == []


def test_docx_guideline_rejects_archive_path_traversal(tmp_path: Path):
    path = tmp_path / "bad.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("../escape.xml", "bad")
    with pytest.raises(ValueError, match="Unsafe"):
        _docx_content(path)
