"""Synthetic XLSX throughput check. Does not access OCR, LLMs, or source images."""
import tempfile
import time
from pathlib import Path

from openpyxl import load_workbook

from app.services.exports.engine import SYSTEM_COLUMNS, generate_workbook


COLUMNS = [
    {"field_path": f"field_{index}", "label": f"Field {index}", "data_type": "string", "required": False}
    for index in range(6)
] + [
    {"field_path": "amount", "label": "Amount", "data_type": "integer", "required": False},
    {"field_path": "people[].name", "label": "People", "data_type": "string", "required": False},
] + SYSTEM_COLUMNS


def rows(count):
    for index in range(count):
        fields = {f"field_{field}": {"raw_value": f"Historical name {index} / {field}", "status": "supported"}
                  for field in range(6)}
        fields["amount"] = {"raw_value": -index, "status": "supported"}
        fields["people[0].name"] = {"raw_value": f"Élodie {index}", "status": "supported"}
        fields["people[1].name"] = {"raw_value": f"María {index}", "status": "supported"}
        fields["__record_id"] = str(index)
        fields["__document_id"] = str(index // 10)
        yield {"id": str(index), "document_id": str(index // 10), "review_status": "machine_draft", "fields": fields}


def main():
    with tempfile.TemporaryDirectory(prefix="archive-export-bench-") as directory:
        for count in (100, 1_000, 10_000):
            output = Path(directory) / f"{count}.xlsx"
            started = time.perf_counter()
            generate_workbook(output, rows(count), COLUMNS, "draft", {}, {"included_count": count})
            elapsed = time.perf_counter() - started
            workbook = load_workbook(output, read_only=True, data_only=False)
            actual_rows = sum(1 for _ in workbook["Records"].iter_rows(min_row=2, values_only=True))
            workbook.close()
            if actual_rows != count:
                raise RuntimeError(f"Expected {count} rows but found {actual_rows}")
            print(f"{count}: {elapsed:.3f}s, {output.stat().st_size:,} bytes, {actual_rows} rows verified")


if __name__ == "__main__":
    main()
