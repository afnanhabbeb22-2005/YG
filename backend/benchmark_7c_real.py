"""Small real end-to-end 7C benchmark using existing persisted public documents."""
import time
from pathlib import Path

import psutil
from sqlalchemy import select

from app.database.connection import SessionLocal
from app.database.models import Document, DocumentPage, ExtractionTemplate
from app.services.quality_assessment import quality_assessment
from app.services.ocr.contract import RecognitionRequest
from app.services.ocr.recognition_service import recognition_service
from app.services.extraction.service import ExtractionService


def main():
    db = SessionLocal()
    process = psutil.Process()
    try:
        documents = db.scalars(
            select(Document).where(Document.status.in_(["recognized", "rendered"]))
            .order_by(Document.created_at).limit(10)
        ).all()
        total = len(documents)
        print(f"Documents selected: {total}")
        if not total:
            print("No eligible persisted documents found; benchmark not run.")
            return
        started = time.perf_counter()
        stage_times = {"quality": 0.0, "recognition": 0.0, "extraction": 0.0}
        failures = 0
        recognition_text_count = 0
        for document in documents:
            pages = db.scalars(select(DocumentPage).where(
                DocumentPage.document_id == document.id
            ).order_by(DocumentPage.page_number)).all()
            for page in pages:
                stage = time.perf_counter()
                quality_assessment.assess_relative(page.image_path)
                stage_times["quality"] += time.perf_counter() - stage

                stage = time.perf_counter()
                from app.services.storage import storage_service
                result = recognition_service.recognize(RecognitionRequest(
                    image_path=storage_service.get_file_path(page.processed_image_path or page.image_path),
                    language="fr",
                    text_mode="printed",
                    batch_size=1,
                ), quality="clear")
                stage_times["recognition"] += time.perf_counter() - stage
                if result.status != "completed" or not result.text.strip():
                    failures += 1
                    continue
                recognition_text_count += 1

                template = db.scalar(select(ExtractionTemplate).where(
                    ExtractionTemplate.project_id == document.project_id,
                    ExtractionTemplate.is_approved.is_(True),
                ).order_by(ExtractionTemplate.version.desc()))
                if template:
                    stage = time.perf_counter()
                    try:
                        segments = [{
                            "source_id": "benchmark:recognition",
                            "document_id": str(document.id),
                            "page_id": str(page.id),
                            "page_number": page.page_number,
                            "recognition_result_id": "benchmark:recognition",
                            "text": result.text,
                            "geometry": result.geometry,
                            "granularity": "page",
                            "engine": result.selected_engine,
                            "model_id": result.model_id,
                            "engine_version": result.engine_version,
                        }]
                        ExtractionService().extract(template.field_schema, segments)
                    except Exception:
                        failures += 1
                    stage_times["extraction"] += time.perf_counter() - stage

        elapsed = time.perf_counter() - started
        print(f"Elapsed: {elapsed:.3f}s")
        print(f"Quality stage: {stage_times['quality']:.3f}s")
        print(f"Recognition stage: {stage_times['recognition']:.3f}s")
        print(f"Extraction stage: {stage_times['extraction']:.3f}s")
        print(f"Recognition texts: {recognition_text_count}")
        print(f"Failures: {failures}")
        print(f"Final process RSS MB: {process.memory_info().rss / 1024 ** 2:.1f}")
        print("Accuracy: not measured because verified document-level ground truth was not available")
    finally:
        db.close()


if __name__ == "__main__":
    main()
