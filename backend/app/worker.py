"""Single-process Redis-backed recognition worker.

Run from backend with `python -m app.worker`. PostgreSQL remains the source of
truth; the Redis list is a wake-up queue and queued DB rows are rescanned after
timeouts to recover a Redis enqueue interrupted after database commit.
"""
import argparse
import logging
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from uuid import UUID

from sqlalchemy import select, update

from app.database.connection import SessionLocal, redis_client
from app.database.models import ExportJob, ProcessingJob, BulkUploadBatch, BulkUploadItem
from app.services.ocr.job_service import RecognitionJobService
from app.services.ocr.recognition_service import recognition_service
from app.services.extraction.job_service import extraction_job_service
from app.api.exports import EXPORT_QUEUE, next_queued_export_id, process_export
from app.api.bulk import BATCH_QUEUE
from app.services.bulk_processor import bulk_processor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("recognition-worker")
jobs = RecognitionJobService()


def claim(job_id: UUID, worker_id: str):
    """Atomically claim only queued jobs; duplicate Redis messages are harmless."""
    db = SessionLocal()
    try:
        result = db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id, ProcessingJob.status == "queued")
            .values(status="running", current_stage="processing",
                    started_at=datetime.now(timezone.utc), error_message=None,
                    task_id=worker_id)
        )
        db.commit()
        if result.rowcount != 1:
            return None
        claimed = db.get(ProcessingJob, job_id)
        return (claimed.id, claimed.document_id, claimed.processing_config, claimed.job_type)
    finally:
        db.close()


def next_queued_id():
    db = SessionLocal()
    try:
        job_id = db.scalar(select(ProcessingJob.id)
                         .where(ProcessingJob.job_type.in_(["recognition", "extraction"]),
                                ProcessingJob.status == "queued")
                         .order_by(ProcessingJob.created_at))
        if job_id:
            return job_id
        export_id = next_queued_export_id(db)
        if export_id:
            return export_id
        return db.scalar(select(BulkUploadBatch.id).where(
            BulkUploadBatch.status == "queued").order_by(BulkUploadBatch.created_at))
    finally:
        db.close()


def execute(job_id: UUID, worker_id: str):
    claimed = claim(job_id, worker_id)
    if claimed is None:
        db = SessionLocal()
        try:
            batch = db.get(BulkUploadBatch, job_id)
            if batch is not None:
                result = db.execute(update(BulkUploadBatch).where(
                    BulkUploadBatch.id == job_id,
                    BulkUploadBatch.status.in_(["queued", "processing", "running"]),
                    (BulkUploadBatch.claim_expires_at.is_(None) |
                     (BulkUploadBatch.claim_expires_at < datetime.now(timezone.utc))),
                ).values(status="processing", claimed_by=worker_id,
                         claim_expires_at=datetime.now(timezone.utc) + timedelta(minutes=20)))
                db.commit()
                if result.rowcount != 1:
                    return False
                return bulk_processor.process(db, job_id)
            result = db.execute(update(ExportJob).where(
                ExportJob.id == job_id, ExportJob.status == "queued").values(
                status="running", progress=1, error_message=None))
            db.commit()
            if result.rowcount != 1:
                return False
            return process_export(db, job_id)
        finally:
            db.close()
    claimed_id, document_id, config, job_type = claimed
    db = SessionLocal()
    try:
        if job_type == "extraction":
            extraction_job_service.process(db, document_id, config, claimed_id)
        else:
            jobs.process_document(db, document_id, config, claimed_id)
        logger.info("%s job %s finished with status %s", job_type, claimed_id,
                    db.get(ProcessingJob, claimed_id).status)
    except Exception as exc:
        db.rollback()
        current = db.get(ProcessingJob, claimed_id)
        if current:
            current.status, current.current_stage = "failed", "worker_error"
            current.error_message = str(exc)[:4000]
            current.completed_at = datetime.now(timezone.utc)
            db.commit()
        logger.exception("%s job %s failed", job_type, claimed_id)
    finally:
        db.close()
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="process one queued job and exit")
    parser.add_argument("--concurrency", type=int,
                        default=int(os.getenv("OCR_WORKER_CONCURRENCY", "4")),
                        help="concurrent document jobs (1..6, default 4)")
    args = parser.parse_args()
    if not 1 <= args.concurrency <= 6:
        parser.error("--concurrency must be between 1 and 6")
    redis_client.ping()
    lease_key = "recognition:worker:leader"
    worker_id = uuid.uuid4().hex
    lease_seconds = 20
    if not redis_client.set(lease_key, worker_id, nx=True, ex=lease_seconds):
        raise SystemExit("Another recognition worker dispatcher holds the Redis lease")
    stop_heartbeat = threading.Event()

    def maintain_lease():
        renew = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end"
        while not stop_heartbeat.wait(5):
            if not redis_client.eval(renew, 1, lease_key, worker_id, lease_seconds):
                logger.error("Worker lease was lost; stopping dispatcher")
                stop_heartbeat.set()

    heartbeat = threading.Thread(target=maintain_lease, name="recognition-worker-lease", daemon=True)
    heartbeat.start()
    # A dispatcher owns the lease exclusively; running rows left by its prior
    # process are safe to requeue after that process's lease expires.
    db = SessionLocal()
    try:
        abandoned = db.scalars(select(ProcessingJob).where(
            ProcessingJob.job_type.in_(["recognition", "extraction"]), ProcessingJob.status == "running")).all()
        for row in abandoned:
            row.status, row.current_stage = "queued", "recovered_after_worker_restart"
            row.task_id = None
        db.commit()
        for row in abandoned:
            redis_client.lpush(jobs.QUEUE, str(row.id))
        stale_exports = db.scalars(select(ExportJob).where(ExportJob.status == "running")).all()
        for row in stale_exports:
            row.status, row.progress = "queued", 0
            redis_client.lpush(EXPORT_QUEUE, str(row.id))
        stale_batches = db.scalars(select(BulkUploadBatch).where(
            BulkUploadBatch.status.in_(["running", "processing"]))).all()
        for row in stale_batches:
            row.status, row.progress = "queued", 0
            redis_client.lpush(BATCH_QUEUE, str(row.id))
        stale_items = db.scalars(select(BulkUploadItem).where(
            BulkUploadItem.processing_status == "processing",
            (BulkUploadItem.claim_expires_at.is_(None) |
             (BulkUploadItem.claim_expires_at < datetime.now(timezone.utc))))).all()
        for item in stale_items:
            item.processing_status = "pending"
            item.processing_stage = "recovery"
            item.claimed_by = None
            item.claim_expires_at = None
        db.commit()
    finally:
        db.close()
    logger.info("Recognition worker ready; queue=%s concurrency=%s", jobs.QUEUE, args.concurrency)
    futures = set()
    pool = ThreadPoolExecutor(max_workers=1 if args.once else args.concurrency,
                              thread_name_prefix="recognition-job")
    try:
        while True:
            done = {future for future in futures if future.done()}
            futures.difference_update(done)
            if args.once and not futures and done:
                return
            if not args.once and len(futures) >= args.concurrency:
                completed, _ = wait(futures, return_when=FIRST_COMPLETED)
                futures.difference_update(completed)
                continue
            item = redis_client.brpop((jobs.QUEUE, EXPORT_QUEUE, BATCH_QUEUE), timeout=1)
            job_id = None
            if item:
                try:
                    job_id = UUID(item[1])
                except ValueError:
                    logger.warning("Ignoring malformed recognition queue item")
            if job_id is None:
                job_id = next_queued_id()
            if job_id:
                futures.add(pool.submit(execute, job_id, worker_id))
            elif args.once:
                return
    finally:
        pool.shutdown(wait=True, cancel_futures=False)
        recognition_service.engines["paddleocr"].close()
        recognition_service.engines["kraken"].close()
        stop_heartbeat.set()
        heartbeat.join(timeout=2)
        release = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"
        redis_client.eval(release, 1, lease_key, worker_id)


if __name__ == "__main__":
    main()
