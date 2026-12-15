
import uuid
from pathlib import Path

from fastapi import UploadFile, HTTPException
from PIL import Image
from pypdf import PdfReader

from app.config import settings


ALLOWED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".tiff",
    ".tif",
    ".webp"
}

IMAGE_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".tiff": "TIFF",
    ".tif": "TIFF",
    ".webp": "WEBP"
}

CHUNK_SIZE = 1024 * 1024

MAX_FILE_SIZE = (
    settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
)


class StorageService:

    def __init__(self):
        self.root = settings.STORAGE_ROOT.resolve()

    def initialize_storage(self):

        directories = [
            "originals",
            "pages",
            "processed",
            "cropped",
            "guidelines",
            "templates",
            "exports",
            "temp"
        ]

        for directory in directories:
            (self.root / directory).mkdir(
                parents=True,
                exist_ok=True
            )

    def validate_extension(self, filename: str):

        extension = Path(filename).suffix.lower()

        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=415,
                detail=f"Unsupported file format: {extension}"
            )

        return extension

    def validate_file_content(
        self,
        file_path: Path,
        extension: str
    ):

        try:
            if extension == ".pdf":

                with file_path.open("rb") as file:

                    reader = PdfReader(file)

                    if reader.is_encrypted:
                        raise ValueError(
                            "Encrypted PDFs are not supported"
                        )

                    if len(reader.pages) == 0:
                        raise ValueError("PDF contains no pages")

            else:

                with Image.open(file_path) as image:

                    expected_format = IMAGE_FORMATS[extension]

                    if image.format != expected_format:
                        raise ValueError(
                            "File content does not match extension"
                        )

                    image.verify()

        except Exception as error:

            raise HTTPException(
                status_code=400,
                detail="Invalid, corrupted or unsupported document"
            ) from error

    async def save_document(
        self,
        file: UploadFile,
        project_id: uuid.UUID
    ):

        file_path = None
        file_size = 0

        try:

            original_filename = Path(
                (file.filename or "").replace("\\", "/")
            ).name

            if not original_filename:
                raise HTTPException(
                    status_code=400,
                    detail="Filename is missing"
                )

            extension = self.validate_extension(
                original_filename
            )

            document_id = uuid.uuid4()

            unique_filename = f"{document_id}{extension}"

            project_directory = (
                self.root / "originals" / str(project_id)
            )

            project_directory.mkdir(
                parents=True,
                exist_ok=True
            )

            file_path = project_directory / unique_filename

            with file_path.open("wb") as buffer:

                while chunk := await file.read(CHUNK_SIZE):

                    file_size += len(chunk)

                    if file_size > MAX_FILE_SIZE:
                        raise HTTPException(
                            status_code=413,
                            detail=(
                                "File exceeds "
                                f"{settings.MAX_UPLOAD_SIZE_MB} MB"
                            )
                        )

                    buffer.write(chunk)

            if file_size == 0:
                raise HTTPException(
                    status_code=400,
                    detail="Uploaded file is empty"
                )

            self.validate_file_content(
                file_path,
                extension
            )

            return {
                "document_id": document_id,
                "original_filename": original_filename,
                "stored_filename": unique_filename,
                "storage_path": file_path.relative_to(
                    self.root
                ).as_posix(),
                "file_type": extension.lstrip("."),
                "file_size": file_size
            }

        except Exception:

            if file_path is not None:
                file_path.unlink(missing_ok=True)

            raise

        finally:
            await file.close()

    def get_file_path(self, relative_path: str):

        full_path = (
            self.root / relative_path
        ).resolve()

        if not full_path.is_relative_to(self.root):
            raise HTTPException(
                status_code=403,
                detail="Invalid storage path"
            )

        if not full_path.is_file():
            raise HTTPException(
                status_code=404,
                detail="File not found"
            )

        return full_path


storage_service = StorageService()
