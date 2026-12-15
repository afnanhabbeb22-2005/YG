
from pathlib import Path
from uuid import UUID

import cv2
import numpy as np

from skimage.filters import threshold_sauvola

from app.services.storage import storage_service


class ImageProcessor:

    def __init__(self):

        self.root = storage_service.root

    def load_image(self, image_path: Path):

        image = cv2.imread(
            str(image_path),
            cv2.IMREAD_COLOR
        )

        if image is None:
            raise ValueError("Unable to load image")

        return image

    # Convert to grayscale
    def grayscale(self, image):

        return cv2.cvtColor(
            image,
            cv2.COLOR_BGR2GRAY
        )

    # Remove image noise
    def denoise(self, image):

        return cv2.fastNlMeansDenoising(
            image,
            None,
            h=10,
            templateWindowSize=7,
            searchWindowSize=21
        )

    # Improve local contrast
    def enhance_contrast(self, image):

        clahe = cv2.createCLAHE(
            clipLimit=2.0,
            tileGridSize=(8, 8)
        )

        return clahe.apply(image)

    # Correct uneven illumination
    def correct_background(self, image):

        background = cv2.GaussianBlur(
            image,
            (0, 0),
            sigmaX=25,
            sigmaY=25
        )

        background = np.maximum(
            background,
            1
        )

        corrected = cv2.divide(
            image,
            background,
            scale=255
        )

        return corrected

    # Improve character edges
    def sharpen(self, image):

        blurred = cv2.GaussianBlur(
            image,
            (0, 0),
            sigmaX=1.0
        )

        return cv2.addWeighted(
            image,
            1.5,
            blurred,
            -0.5,
            0
        )

    # Historical document binarization
    def sauvola_binarization(self, image):

        threshold = threshold_sauvola(
            image,
            window_size=31,
            k=0.2
        )

        binary = (
            image > threshold
        ).astype(np.uint8) * 255

        return binary

    # Alternative binarization
    def otsu_binarization(self, image):

        _, binary = cv2.threshold(
            image,
            0,
            255,
            cv2.THRESH_BINARY
            + cv2.THRESH_OTSU
        )

        return binary

    # Save processed image
    def save_image(
        self,
        image,
        output_directory: Path,
        filename: str
    ):

        output_path = output_directory / filename

        success = cv2.imwrite(
            str(output_path),
            image
        )

        if not success:
            raise ValueError(
                f"Failed to save {filename}"
            )

        return output_path.relative_to(
            self.root
        ).as_posix()

    # Complete preprocessing pipeline
    def process_page(
        self,
        page_id: UUID,
        image_path: str
    ):

        source_path = storage_service.get_file_path(
            image_path
        )

        output_directory = (
            self.root /
            "processed" /
            str(page_id)
        )

        output_directory.mkdir(
            parents=True,
            exist_ok=True
        )

        original = self.load_image(source_path)

        gray = self.grayscale(original)

        denoised = self.denoise(gray)

        corrected = self.correct_background(
            denoised
        )

        enhanced = self.enhance_contrast(
            denoised
        )

        sharpened = self.sharpen(enhanced)

        sauvola = self.sauvola_binarization(
            enhanced
        )

        otsu = self.otsu_binarization(
            enhanced
        )

        variants = {
            "grayscale": gray,
            "denoised": denoised,
            "background_corrected": corrected,
            "enhanced": enhanced,
            "sharpened": sharpened,
            "sauvola": sauvola,
            "otsu": otsu
        }

        saved_images = {}

        for name, image in variants.items():

            saved_images[name] = self.save_image(
                image,
                output_directory,
                f"{name}.png"
            )

        return {
            "page_id": str(page_id),
            "original_image": image_path,
            "width": original.shape[1],
            "height": original.shape[0],
            "variants": saved_images
        }


image_processor = ImageProcessor()
