
import os
from pathlib import Path
from time import perf_counter


# Configure model storage before importing PaddleOCR
PROJECT_ROOT = Path(__file__).resolve().parent.parent

MODEL_ROOT = PROJECT_ROOT / "models"

PADDLE_CACHE = MODEL_ROOT / "paddleocr"

PADDLE_CACHE.mkdir(
    parents=True,
    exist_ok=True
)

os.environ["PADDLE_PDX_CACHE_HOME"] = str(PADDLE_CACHE)
os.environ["PADDLE_HOME"] = str(PADDLE_CACHE)
os.environ["HF_HOME"] = str(MODEL_ROOT / "huggingface")

import paddle
from paddleocr import PaddleOCR


def main():

    print("=" * 60)
    print("Historical Document AI - OCR Initialization")
    print("=" * 60)

    print("PaddlePaddle version:", paddle.__version__)
    print("Device: CPU")
    print("Model cache:", PADDLE_CACHE)

    print("\nInitializing OCR models...\n")

    start_time = perf_counter()

    ocr = PaddleOCR(
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="latin_PP-OCRv5_mobile_rec",

        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,

        device="cpu",
        cpu_threads=6,
        enable_mkldnn=False,

        text_recognition_batch_size=4
    )

    elapsed_time = perf_counter() - start_time

    print("\n" + "=" * 60)

    print("PaddleOCR models initialized successfully")

    print(
        "Detection model:",
        "PP-OCRv5_mobile_det"
    )

    print(
        "Recognition model:",
        "latin_PP-OCRv5_mobile_rec"
    )

    print("Inference device: CPU")

    print(
        "Initialization time:",
        round(elapsed_time, 2),
        "seconds"
    )

    print("=" * 60)


if __name__ == "__main__":
    main()
