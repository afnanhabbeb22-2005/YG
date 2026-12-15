from contextlib import asynccontextmanager
from app.api.cropping import router as cropping_router
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.projects import router as projects_router
from app.config import settings
from app.api.documents import router as documents_router
from app.api.preprocessing import router as preprocessing_router
from app.api.pages import router as pages_router
from app.api.recognition import router as recognition_router
from app.api.extraction import router as extraction_router
from app.api.guidelines import router as guidelines_router
from app.api.extraction_review import router as extraction_review_router
from app.api.exports import router as exports_router
from app.api.bulk import router as bulk_router
from app.database.connection import (
    check_database,
    check_redis
)
from app.services.ocr.recognition_service import recognition_service
from app.api.auth import router as auth_router
from app.services.auth import authorize_request


@asynccontextmanager
async def lifespan(_app):
    try:
        yield
    finally:
        recognition_service.engines["paddleocr"].close()
        recognition_service.engines["kraken"].close()


app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "AI-powered multilingual historical "
        "document processing system"
    ),
    version=settings.APP_VERSION,
    lifespan=lifespan
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)
app.include_router(auth_router)
_protected = [Depends(authorize_request)]
app.include_router(projects_router, dependencies=_protected)
app.include_router(preprocessing_router, dependencies=_protected)
app.include_router(documents_router, dependencies=_protected)
app.include_router(cropping_router, dependencies=_protected)
app.include_router(pages_router, dependencies=_protected)
app.include_router(recognition_router, dependencies=_protected)
app.include_router(extraction_router, dependencies=_protected)
app.include_router(guidelines_router, dependencies=_protected)
app.include_router(extraction_review_router, dependencies=_protected)
app.include_router(exports_router, dependencies=_protected)
app.include_router(bulk_router, dependencies=_protected)



@app.get("/")
def root():
    return {
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running"
    }


@app.get("/health")
def health():

    database_status = check_database()
    redis_status = check_redis()

    healthy = database_status and redis_status

    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "status": "healthy" if healthy else "degraded",
            "backend": "FastAPI",
            "postgresql": (
                "connected" if database_status
                else "disconnected"
            ),
            "redis": (
                "connected" if redis_status
                else "disconnected"
            )
        }
    )
