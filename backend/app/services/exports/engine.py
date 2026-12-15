"""Safe, schema-driven XLSX generation and client workbook inspection."""
from __future__ import annotations

import io
import json
import re
import zipfile
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill

MAX_WORKBOOK_BYTES = 20 * 1024 * 1024
MAX_EXPANDED_BYTES = 150 * 1024 * 1024
MAX_ZIP_ENTRIES = 2_000
MAX_HEADER_ROW = 500
MAX_TEMPLATE_CELLS = 2_000_000
SYSTEM_COLUMNS = [
    {"field_path": "__record_id", "label": "Record ID", "data_type": "string", "required": False},
    {"field_path": "__document_id", "label": "Document ID", "data_type": "string", "required": False},
]


def validate_workbook(data: bytes) -> list[str]:
    if not data or len(data) > MAX_WORKBOOK_BYTES:
        raise ValueError("Workbook must be non-empty and at most 20 MB")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_ENTRIES:
                raise ValueError("Workbook archive has too many entries")
            expanded = sum(item.file_size for item in entries)
            if expanded > MAX_EXPANDED_BYTES:
                raise ValueError("Workbook archive expands beyond the 150 MB limit")
            if any(item.file_size > 100 * 1024 * 1024 for item in entries):
                raise ValueError("Workbook contains an oversized archive member")
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise ValueError("File is not a valid XLSX workbook")
            if any(name.lower() == "xl/vbaproject.bin" for name in names):
                raise ValueError("Macro-enabled workbooks are not accepted")
    except zipfile.BadZipFile as exc:
        raise ValueError("File is not a valid XLSX workbook") from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        sheets = list(workbook.sheetnames)
        for sheet in workbook.worksheets:
            if sheet.max_row * max(sheet.max_column, 1) > MAX_TEMPLATE_CELLS:
                workbook.close()
                raise ValueError("Workbook worksheet exceeds the 2 million-cell safety limit")
        workbook.close()
        if not sheets:
            raise ValueError("Workbook must contain at least one worksheet")
        return sheets
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Workbook cannot be safely read: {exc}") from exc


def preview_headers(data: bytes, worksheet: str, header_row: int = 1) -> list[dict[str, Any]]:
    if not 1 <= header_row <= MAX_HEADER_ROW:
        raise ValueError(f"Header row must be between 1 and {MAX_HEADER_ROW}")
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        if worksheet not in workbook.sheetnames:
            raise ValueError("Worksheet does not exist in this workbook")
        sheet = workbook[worksheet]
        values = next(sheet.iter_rows(min_row=header_row, max_row=header_row, values_only=True), ())
        return [{"column_index": i + 1, "column_letter": _column_letter(i + 1),
                 "header": str(value)[:255] if value is not None else ""}
                for i, value in enumerate(values) if value is not None or i == 0]
    finally:
        workbook.close()


def validate_formula_destinations(path: Path, worksheet: str, start_row: int, columns: list[int]) -> None:
    """Prevent a mapped write from replacing any pre-existing client formula."""
    workbook = load_workbook(path, read_only=False, data_only=False, keep_links=False)
    try:
        if worksheet not in workbook.sheetnames:
            raise ValueError("Worksheet does not exist in this workbook")
        sheet = workbook[worksheet]
        for column_index in columns:
            for row_index in range(start_row, sheet.max_row + 1):
                if sheet.cell(row_index, column_index).data_type == "f":
                    raise ValueError(
                        f"Mapped destination {sheet.cell(row_index, column_index).coordinate} "
                        "contains an existing formula; map this field to a different column"
                    )
            for merged_range in sheet.merged_cells.ranges:
                if merged_range.max_row >= start_row and merged_range.min_col <= column_index <= merged_range.max_col:
                    raise ValueError(
                        f"Mapped destination column intersects merged cells {merged_range}; "
                        "map this field to a different column"
                    )
    finally:
        workbook.close()


def _column_letter(index: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(index)


def flatten_schema(fields: list[dict], prefix: str = "") -> list[dict[str, Any]]:
    columns = []
    for field in fields:
        field_id = field["field_id"]
        path = f"{prefix}.{field_id}" if prefix else field_id
        kind = field.get("data_type", "string")
        if kind == "object":
            columns.extend(flatten_schema(field.get("fields", []), path))
        elif kind == "list" and (field.get("items") or {}).get("data_type") == "object":
            columns.extend(flatten_schema(field["items"].get("fields", []), path + "[]"))
        else:
            constraints = field.get("constraints") or {}
            aliases = field.get("aliases") or constraints.get("aliases") or []
            if isinstance(aliases, str):
                aliases = [aliases]
            columns.append({"field_path": path, "label": field.get("display_name") or field_id,
                            "description": field.get("description") or "",
                            "aliases": [alias for alias in aliases if isinstance(alias, str)],
                            "data_type": kind, "required": bool(field.get("required"))})
    return columns


def suggest_mapping(headers: list[dict], columns: list[dict]) -> list[dict]:
    """Return suggestions only; callers must explicitly approve mappings."""
    def norm(text: str) -> str:
        ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-z0-9]", "", ascii_text.lower())

    def words(text: str) -> set[str]:
        ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
        return set(re.findall(r"[a-z0-9]+", ascii_text.lower()))

    result = []
    for header in headers:
        header_text = str(header["header"])
        header_norm = norm(header_text)
        header_words = words(header_text)
        matches: list[tuple[int, dict]] = []
        for column in columns:
            names = [str(column.get("label") or ""), str(column.get("field_path") or ""),
                     str(column.get("field_path", "").split(".")[-1])]
            aliases = column.get("aliases") or []
            exact_values = names + [str(alias) for alias in aliases]
            score = 0
            if header_norm and any(header_norm == norm(value) for value in exact_values):
                score = 100
            elif len(header_words) >= 2 and any(
                header_words.issubset(words(value)) for value in exact_values
            ):
                score = 80
            elif len(header_words) >= 2 and header_words.issubset(
                words(str(column.get("description") or ""))
            ):
                score = 60
            if score:
                matches.append((score, column))
        best_score = max((score for score, _ in matches), default=0)
        best = [column for score, column in matches if score == best_score]
        result.append({**header, "suggestion": best[0]["field_path"] if len(best) == 1 else None,
                       "suggestion_approved": False})
    return result


def _field_value(fields: dict, path: str) -> tuple[Any, str]:
    """Resolve schema paths, including flattened repeated-item review locators."""
    if path == "__record_id":
        return fields.get("__record_id"), "approved"
    if path == "__document_id":
        return fields.get("__document_id"), "approved"
    if path in fields:
        return _stored_value(fields[path])
    repeated = re.fullmatch(r"(.+)\[\]\.([A-Za-z][A-Za-z0-9_.-]*)", path)
    if repeated:
        prefix, child = repeated.groups()
        values = []
        pattern = re.compile(rf"^{re.escape(prefix)}\[(\d+)\]\.{re.escape(child)}$")
        instances = sorted(((int(m.group(1)), v) for key, v in fields.items() if (m := pattern.fullmatch(key))), key=lambda item: item[0])
        for _, field in instances:
            value, _ = _stored_value(field)
            if value is not None:
                values.append(value)
        if values:
            return values, "supported"
    parts = path.replace("[]", "").split(".")
    key = parts[-1]
    if key in fields:
        return _stored_value(fields[key])
    root = fields.get(parts[0])
    value, status = _stored_value(root) if root is not None else (None, "missing")
    for part in parts[1:]:
        if isinstance(value, dict):
            value = value.get(part)
        elif isinstance(value, list):
            value = [item.get(part) if isinstance(item, dict) else item for item in value]
        else:
            value = None
            break
    return value, status if value is not None else "missing"


def _stored_value(item: Any) -> tuple[Any, str]:
    if not isinstance(item, dict):
        return item, "supported" if item is not None else "missing"
    review = item.get("review") or {}
    status = review.get("status") or item.get("status", "missing")
    if "value" in review:
        return review.get("value"), status
    # Preserve the recognizer/extractor's literal historical form for drafts.
    # Verified records use the explicit human-reviewed value above.
    value = item.get("raw_value") if "raw_value" in item else item.get("normalized_value")
    return value, status


def _format_value(value: Any, data_type: str, status: str, blank_values: str) -> Any:
    if value is None or status in {"missing", "illegible"}:
        if blank_values == "status_markers" and status in {"missing", "illegible"}:
            return "[ILLEGIBLE]" if status == "illegible" else "[MISSING]"
        return None
    if data_type == "boolean" and isinstance(value, bool):
        return value
    if data_type in {"integer", "decimal"} and isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return value
    if isinstance(value, list) and all(item is None or isinstance(item, (str, int, float, bool)) for item in value):
        return " | ".join(str(item) for item in value if item is not None)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    # Dates and all string-like values remain text: historical calendars and
    # leading-zero identifiers must never be guessed or coerced by Excel.
    return str(value)


def _verified_only(value: Any, status: str, mode: str) -> tuple[Any, str]:
    if mode == "verified" and status not in {"approved", "edited", "missing", "illegible"}:
        return None, "unsupported"
    return value, status


def _put(cell, value: Any):
    cell.value = value
    if isinstance(value, str):
        # Explicit string cell type prevents formula interpretation without
        # changing the visible text or turning negative numeric values into text.
        cell.data_type = "s"
    return cell


def _make_extra_sheets(workbook, extras):
    sheets = {}
    if extras.get("include_issues"):
        sheets["issues"] = workbook.create_sheet("Review issues")
        sheets["issues"].append(["Record ID", "Document ID", "Record status", "Field", "Field status", "Issues", "Value"])
    if extras.get("include_evidence"):
        sheets["evidence"] = workbook.create_sheet("Evidence")
        sheets["evidence"].append(["Record ID", "Document ID", "Field", "Page", "Source ID", "Quote", "Geometry"])
    return sheets


def _append_extra_rows(sheets, row):
    issue_sheet = sheets.get("issues")
    evidence_sheet = sheets.get("evidence")
    if not issue_sheet and not evidence_sheet:
        return
    for field_id, field in row["fields"].items():
        if field_id.startswith("__"):
            continue
        status = (field.get("review") or {}).get("status") or field.get("status", "missing")
        issues = field.get("issues", [])
        if issue_sheet and (status not in {"supported", "approved", "edited"} or issues):
            value, _ = _stored_value(field)
            values = [row["id"], row["document_id"], row["review_status"], field_id, status,
                      "; ".join(map(str, issues)), json.dumps(value, ensure_ascii=False, default=str) if value is not None else ""]
            issue_sheet.append([_put(WriteOnlyCell(issue_sheet), str(value)) for value in values])
        evidence = (field.get("review") or {}).get("evidence") or field.get("evidence") or []
        if evidence_sheet:
            for item in evidence:
                values = [row["id"], row["document_id"], field_id, item.get("page_number", ""),
                          item.get("source_id", ""), item.get("quote", ""),
                          json.dumps(item.get("geometry"), ensure_ascii=False) if item.get("geometry") else ""]
                evidence_sheet.append([_put(WriteOnlyCell(evidence_sheet), str(value)) for value in values])


def _summary_sheet(workbook, extras, mode, provenance):
    if not extras.get("include_summary"):
        return
    sheet = workbook.create_sheet("Processing summary")
    for row in (("Export mode", mode), ("Generated at (UTC)", datetime.now(timezone.utc).isoformat()),
                ("Included records", provenance.get("included_count", 0)),
                ("Excluded records", provenance.get("excluded_total", 0)),
                ("Requester", provenance.get("requester", "")),
                ("Extraction template", provenance.get("template_name", "")),
                ("Extraction template version", provenance.get("template_version", ""))):
        sheet.append([_put(WriteOnlyCell(sheet), value) for value in row])


def _new_workbook(columns: list[dict], records, mode: str, blank_values: str,
                  extras: dict, provenance: dict) -> Workbook:
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Records")
    headers = [column["label"] for column in columns]
    header = []
    for label in headers:
        cell = WriteOnlyCell(sheet, value=str(label))
        cell.data_type = "s"
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="142B3B")
        header.append(cell)
    sheet.append(header)
    sheet.freeze_panes = "A2"
    if headers:
        sheet.auto_filter.ref = f"A1:{_column_letter(len(headers))}{int(provenance.get('included_count', 0)) + 1}"
    other_sheets = _make_extra_sheets(workbook, extras)
    # Append extra rows during the same streaming pass as the data worksheet.
    for row in records:
        output = []
        for column in columns:
            value, status = _field_value(row["fields"], column["field_path"])
            value, status = _verified_only(value, status, mode)
            output.append(_format_value(value, column["data_type"], status, blank_values))
        sheet.append([_put(WriteOnlyCell(sheet), value) for value in output])
        _append_extra_rows(other_sheets, row)
    _summary_sheet(workbook, extras, mode, provenance)
    return workbook


def generate_workbook(path: Path, records, columns: list[dict], mode: str,
                      config: dict, provenance: dict, template_path: Path | None = None) -> None:
    blank_values = config.get("blank_values", "blank")
    extras = {key: bool(config.get(key, False)) for key in ("include_issues", "include_evidence", "include_summary")}
    if template_path is None:
        workbook = _new_workbook(columns, records, mode, blank_values, extras, provenance)
        workbook.save(path)
        return
    workbook = load_workbook(template_path, read_only=False, data_only=False, keep_links=False)
    try:
        sheet_name = config["worksheet"]
        if sheet_name not in workbook.sheetnames:
            raise ValueError("Mapped worksheet is missing from the preserved template")
        sheet = workbook[sheet_name]
        start_row = int(config["start_row"])
        other_sheets = _make_extra_sheets(workbook, extras)
        for row_index, row in enumerate(records, start=start_row):
            for column in columns:
                value, status = _field_value(row["fields"], column["field_path"])
                value, status = _verified_only(value, status, mode)
                target = sheet.cell(row_index, int(column["column_index"]))
                _put(target, _format_value(value, column["data_type"], status, blank_values))
            _append_extra_rows(other_sheets, row)
        # Extra worksheets are created only from explicit user-approved mapping options.
        _summary_sheet(workbook, extras, mode, provenance)
        workbook.save(path)
    finally:
        workbook.close()

