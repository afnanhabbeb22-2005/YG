
import json
from pathlib import Path
from time import perf_counter

import paddle
import paddleocr

from paddleocr import TextRecognition


PROJECT_ROOT = Path(__file__).resolve().parent.parent

MODEL_DIR = (
    PROJECT_ROOT /
    "models" /
    "paddleocr" /
    "official_models" /
    "latin_PP-OCRv5_mobile_rec"
)

IMAGE_PATH = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark" /
    "independent_validation" /
    "regions" /
    "FRA_VAL_001" /
    "REF_001.png"
)

EXPECTED_TEXT = "PROVINCE"


def main():

    print("=" * 70)
    print("PADDLEOCR STANDALONE RECOGNITION TEST")
    print("=" * 70)

    print("PaddlePaddle:", paddle.__version__)
    print("PaddleOCR:", paddleocr.__version__)

    print("Model directory:", MODEL_DIR)
    print("Input image:", IMAGE_PATH)

    print("Device: CPU")
    print("CPU threads: 6")

    if not MODEL_DIR.is_dir():
        raise FileNotFoundError(MODEL_DIR)

    if not IMAGE_PATH.is_file():
        raise FileNotFoundError(IMAGE_PATH)

    print("\nLOCAL MODEL FILES")

    for file in MODEL_DIR.iterdir():

        if file.is_file():

            print(
                file.name,
                "|",
                round(
                    file.stat().st_size / 1024 / 1024,
                    2
                ),
                "MB"
            )

    print("\nLoading recognition model...")

    start = perf_counter()

    model = TextRecognition(
        model_name="latin_PP-OCRv5_mobile_rec",
        model_dir=str(MODEL_DIR),
        device="cpu",
        cpu_threads=6,
        enable_mkldnn=False
    )

    load_time = perf_counter() - start

    print(
        "Model loading time:",
        round(load_time, 2),
        "seconds"
    )

    print("\nRunning recognition...")

    start = perf_counter()

    results = list(
        model.predict(
            input=str(IMAGE_PATH),
            batch_size=1
        )
    )

    inference_time = perf_counter() - start

    if len(results) != 1:

        raise RuntimeError(
            f"Expected one result, got {len(results)}"
        )

    result = results[0]

    payload = result.json

    if isinstance(payload, str):
        payload = json.loads(payload)

    data = payload.get("res", payload)

    prediction = str(
        data["rec_text"]
    ).strip()

    confidence = float(
        data["rec_score"]
    )

    print("\n" + "=" * 70)

    print("STANDALONE RECOGNITION RESULT")

    print("=" * 70)

    print("Expected text:", EXPECTED_TEXT)

    print("Predicted text:", prediction)

    print(
        "Recognition confidence:",
        f"{confidence:.2%}"
    )

    print(
        "Exact match:",
        prediction == EXPECTED_TEXT
    )

    print(
        "Inference time:",
        round(inference_time, 3),
        "seconds"
    )

    print("Text detection used: False")

    print("Local model loaded: True")

    print("=" * 70)

    print("STANDALONE RECOGNITION TEST COMPLETED")

    print("=" * 70)


if __name__ == "__main__":

    main()
