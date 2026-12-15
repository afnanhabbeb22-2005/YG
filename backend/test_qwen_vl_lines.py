
import json
import base64
import unicodedata

from io import BytesIO
from pathlib import Path
from time import perf_counter

import httpx

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"

MODEL = "qwen3-vl:2b-instruct"

URL = "http://127.0.0.1:11434"

PAGE_RESULTS = (
    PROJECT_ROOT /
    "storage" /
    "ocr_results" /
    PAGE_ID
)

INPUT_DIR = (
    PAGE_RESULTS /
    "kraken" /
    "line_inspection"
)

OUTPUT_DIR = PAGE_RESULTS / "qwen_vl_lines"

KRAKEN_RESULT = (
    PAGE_RESULTS /
    "kraken" /
    "recognition" /
    "ocr_result.json"
)

TEST_LINES = [
    3, 5, 28, 29, 30, 38, 40, 58
]

REFERENCES = {
    3: "PROVINCE",
    5: "ARRONDISSEMENT",
    28: "province de Luxembourg, sont comparus"
}

PROMPT = (
    "Transcribe only the visible text in this "
    "small historical French document image. "
    "Do not translate or explain. "
    "Do not guess missing words. "
    "Use [ILLEGIBLE] for unreadable words. "
    "Return only the visible transcription."
)


def encode_image(image):

    buffer = BytesIO()

    image.save(buffer, format="PNG")

    return base64.b64encode(
        buffer.getvalue()
    ).decode("utf-8")


def edit_distance(a, b):

    previous = list(range(len(b) + 1))

    for i, ca in enumerate(a, 1):

        current = [i]

        for j, cb in enumerate(b, 1):

            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (ca != cb)
                )
            )

        previous = current

    return previous[-1]


def normalize(text):

    return unicodedata.normalize(
        "NFC", text
    ).strip()


def calculate_cer(reference, prediction):

    reference = normalize(reference)

    prediction = normalize(prediction)

    if not reference:
        return None

    return (
        edit_distance(reference, prediction)
        / len(reference)
    )


def prepare_image(image):

    image = image.convert("RGB")

    # Enlarge small text without altering
    # its aspect ratio.
    scale = min(
        3.0,
        1600 / image.width,
        max(1.0, 96 / image.height)
    )

    if scale > 1:

        image = image.resize(
            (
                round(image.width * scale),
                round(image.height * scale)
            ),
            Image.Resampling.LANCZOS
        )

    # Add white margins around the text.
    canvas = Image.new(
        "RGB",
        (image.width + 32, image.height + 32),
        "white"
    )

    canvas.paste(image, (16, 16))

    return canvas


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    with KRAKEN_RESULT.open(
        "r", encoding="utf-8"
    ) as file:

        kraken_data = json.load(file)

    kraken_lines = {
        line["line_number"]: line
        for line in kraken_data["lines"]
    }

    results = []
    failures = []

    print("=" * 70)
    print("QWEN LINE-LEVEL RECOGNITION BENCHMARK")
    print("=" * 70)

    start_total = perf_counter()

    with httpx.Client(timeout=600.0) as client:

        try:

            for number in TEST_LINES:

                print("\n" + "=" * 70)
                print(f"Testing line {number:03d}")

                try:

                    image_path = (
                        INPUT_DIR /
                        f"line_{number:03d}.png"
                    )

                    with Image.open(image_path) as source:

                        image = prepare_image(source)

                    region_dir = (
                        OUTPUT_DIR /
                        f"line_{number:03d}"
                    )

                    region_dir.mkdir(
                        parents=True,
                        exist_ok=True
                    )

                    image.save(
                        region_dir / "input.png"
                    )

                    payload = {
                        "model": MODEL,

                        "messages": [
                            {
                                "role": "user",
                                "content": PROMPT,
                                "images": [
                                    encode_image(image)
                                ]
                            }
                        ],

                        "stream": False,

                        "keep_alive": "5m",

                        "options": {
                            "temperature": 0.1,
                            "seed": 42,
                            "num_ctx": 4096,
                            "num_predict": 128,
                            "num_thread": 8,
                            "num_gpu": 0,
                            "repeat_penalty": 1.15,
                            "repeat_last_n": 128
                        }
                    }

                    start = perf_counter()

                    response = client.post(
                        f"{URL}/api/chat",
                        json=payload
                    )

                    response.raise_for_status()

                    raw = response.json()

                    elapsed = perf_counter() - start

                    prediction = (
                        raw.get("message", {})
                        .get("content", "")
                        .strip()
                    )

                    kraken_text = (
                        kraken_lines.get(number, {})
                        .get("text", "")
                    )

                    reference = REFERENCES.get(number)

                    result = {
                        "line_number": number,
                        "reference": reference,
                        "kraken_text": kraken_text,
                        "qwen_text": prediction,

                        "processing_time_seconds":
                            round(elapsed, 2),

                        "done_reason":
                            raw.get("done_reason"),

                        "generated_tokens":
                            raw.get("eval_count", 0),

                        "requires_verification": True,

                        "kraken_cer": (
                            calculate_cer(
                                reference,
                                kraken_text
                            )
                            if reference else None
                        ),

                        "qwen_cer": (
                            calculate_cer(
                                reference,
                                prediction
                            )
                            if reference else None
                        )
                    }

                    (region_dir / "raw_text.txt").write_text(
                        prediction,
                        encoding="utf-8"
                    )

                    (region_dir / "result.json").write_text(
                        json.dumps(
                            result,
                            indent=4,
                            ensure_ascii=False
                        ),
                        encoding="utf-8"
                    )

                    (region_dir / "ollama_response.json").write_text(
                        json.dumps(
                            raw,
                            indent=4,
                            ensure_ascii=False
                        ),
                        encoding="utf-8"
                    )

                    results.append(result)

                    print("Kraken:", kraken_text)
                    print("Qwen:", prediction)

                    if reference:

                        print("Reference:", reference)

                        print(
                            "Kraken CER:",
                            f'{result["kraken_cer"]:.2%}'
                        )

                        print(
                            "Qwen CER:",
                            f'{result["qwen_cer"]:.2%}'
                        )

                    print(
                        "Processing time:",
                        round(elapsed, 2),
                        "seconds"
                    )

                    print(
                        "Completion reason:",
                        result["done_reason"]
                    )

                except Exception as error:

                    print("Line failed:", str(error))

                    if isinstance(
                        error,
                        httpx.HTTPStatusError
                    ):
                        print(error.response.text)

                    failures.append({
                        "line_number": number,
                        "error": str(error)
                    })

        finally:

            try:

                client.post(
                    f"{URL}/api/generate",
                    json={
                        "model": MODEL,
                        "keep_alive": 0
                    },
                    timeout=30.0
                ).raise_for_status()

                print("\nModel unload requested.")

            except Exception as error:

                print("Unload warning:", error)

    evaluated = [
        result for result in results
        if result["reference"] is not None
    ]

    reference_chars = sum(
        len(normalize(item["reference"]))
        for item in evaluated
    )

    kraken_errors = sum(
        edit_distance(
            normalize(item["reference"]),
            normalize(item["kraken_text"])
        )
        for item in evaluated
    )

    qwen_errors = sum(
        edit_distance(
            normalize(item["reference"]),
            normalize(item["qwen_text"])
        )
        for item in evaluated
    )

    kraken_cer = (
        kraken_errors / reference_chars
        if reference_chars else None
    )

    qwen_cer = (
        qwen_errors / reference_chars
        if reference_chars else None
    )

    summary = {
        "model": MODEL,
        "successful_lines": len(results),
        "failed_lines": failures,
        "evaluated_reference_lines": len(evaluated),
        "reference_characters": reference_chars,
        "kraken_sample_cer": kraken_cer,
        "qwen_sample_cer": qwen_cer,

        "total_processing_time_seconds":
            round(perf_counter() - start_total, 2),

        "results": results
    }

    (OUTPUT_DIR / "benchmark_summary.json").write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 70)
    print("LINE-LEVEL BENCHMARK COMPLETED")
    print("=" * 70)

    print("Successful lines:", len(results))
    print("Failed lines:", len(failures))
    print("Evaluated reference lines:", len(evaluated))

    if reference_chars:

        print("Kraken sample CER:", f"{kraken_cer:.2%}")
        print("Qwen sample CER:", f"{qwen_cer:.2%}")

    print(
        "Total processing time:",
        summary["total_processing_time_seconds"]
    )

    print("Output directory:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
