
from pathlib import Path
from uuid import UUID
import shutil

import pypdfium2 as pdfium
from PIL import Image, ImageOps, ImageSequence

from app.services.storage import storage_service


class DocumentRenderer:

    def __init__(self):
        self.root = storage_service.root

        # PDF rendering quality
        self.dpi = 300

        # Initial resource limits
        self.max_pages = 500
        self.max_pixels = 50_000_000

    def validate_dimensions(self, width, height):

        if width * height > self.max_pixels:
            raise ValueError(
                "Page exceeds maximum image dimensions"
            )

    def render_document(
        self,
        document_id: UUID,
        storage_path: str
    ):

        source_path = storage_service.get_file_path(
            storage_path
        )

        output_directory = (
            self.root / "pages" / str(document_id)
        )

        # Do not overwrite an existing rendering
        output_directory.mkdir(
            parents=True,
            exist_ok=False
        )

        try:

            extension = source_path.suffix.lower()

            if extension == ".pdf":

                pages = self.render_pdf(
                    source_path,
                    output_directory
                )

            else:

                pages = self.render_image(
                    source_path,
                    output_directory
                )

            if not pages:
                raise ValueError("No pages were extracted")

            return pages

        except Exception:

            shutil.rmtree(
                output_directory,
                ignore_errors=True
            )

            raise

    def render_pdf(
        self,
        source_path: Path,
        output_directory: Path
    ):

        pages = []
        pdf = pdfium.PdfDocument(str(source_path))

        try:

            if len(pdf) > self.max_pages:
                raise ValueError(
                    "PDF exceeds maximum page limit"
                )

            scale = self.dpi / 72

            for index in range(len(pdf)):

                page = pdf[index]

                try:

                    width, height = page.get_size()

                    self.validate_dimensions(
                        int(width * scale + 1),
                        int(height * scale + 1)
                    )

                    bitmap = page.render(scale=scale)

                    try:

                        image = bitmap.to_pil().convert("RGB")

                        try:

                            page_info = self.save_page(
                                image,
                                index + 1,
                                output_directory
                            )

                            pages.append(page_info)

                        finally:
                            image.close()

                    finally:
                        bitmap.close()

                finally:
                    page.close()

        finally:
            pdf.close()

        return pages

    def render_image(
        self,
        source_path: Path,
        output_directory: Path
    ):

        pages = []

        with Image.open(source_path) as source:

            frame_count = getattr(source, "n_frames", 1)

            if frame_count > self.max_pages:
                raise ValueError(
                    "Image exceeds maximum page limit"
                )

            # TIFF can contain multiple document pages.
            # Other supported image formats use the first frame.
            frames = (
                ImageSequence.Iterator(source)
                if source.format == "TIFF"
                else [source]
            )

            for index, frame in enumerate(frames, start=1):

                self.validate_dimensions(
                    frame.width,
                    frame.height
                )

                image = ImageOps.exif_transpose(
                    frame
                ).convert("RGB")

                try:

                    page_info = self.save_page(
                        image,
                        index,
                        output_directory
                    )

                    pages.append(page_info)

                finally:
                    image.close()

        return pages

    def save_page(
        self,
        image: Image.Image,
        page_number: int,
        output_directory: Path
    ):

        page_path = (
            output_directory /
            f"page_{page_number:04d}.png"
        )

        image.save(
            page_path,
            format="PNG"
        )

        return {
            "page_number": page_number,
            "image_path": page_path.relative_to(
                self.root
            ).as_posix(),
            "width": image.width,
            "height": image.height
        }


document_renderer = DocumentRenderer()
