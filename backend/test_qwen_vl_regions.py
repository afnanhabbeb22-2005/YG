
import json
import base64

from io import BytesIO
from pathlib import Path
from time import perf_counter
from collections import Counter

import httpx

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent

STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"

MODEL_NAME = "qwen3-vl:2b-instruct"

OLLAMA_URL = "http://127.0.0.1:11434"


INPUT_IMAGE = (
    STORAGE_ROOT /
    "cropped" /
    PAGE_ID /
    "region_001.png"
)

OUTPUT_DIR = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID /
    "qwen_vl_regions"
)


# Coordinates are relative to the cropped page.
# Format: left, top, right, bottom.

REGIONS = [
    {
        "id": "region_01",
        "description": "Printed document heading",
        "bbox": (0.27, 0.06, 0.82, 0.20)
    },
    {
        "id": "region_02",
        "description": "First handwritten record section",
        "bbox": (0.27, 0.20, 0.94, 0.39)
    }
]


PROMPT = """
Transcribe the visible French text in this image.

Copy printed and handwritten text exactly.

Do not translate, explain, or complete missing words.

Write [ILLEGIBLE] for unreadable words.

Do not repeat lines.

Return only the transcription.
""".strip()


def encode_image(image):

    buffer = BytesIO()

    image.save(buffer, format="PNG")

    return base64.b64encode(
        buffer.getvalue()
    ).decode("utf-8")


def detect_repetition(text):

    lines = [
        line.strip().casefold()
        for line in text.splitlines()
        if line.strip()
    ]

    counts = Counter(lines)

    duplicate_count = sum(
        count - 1
        for count in counts.values()
        if count > 1
    )

    duplicate_ratio = (
        duplicate_count / len(lines)
        if lines else 0
    )

    return {
        "total_lines": len(lines),

        "unique_lines": len(counts),

        "duplicate_lines": duplicate_count,

        "duplicate_ratio": round(
            duplicate_ratio, 4
        ),

        "repetition_warning": (
            duplicate_ratio > 0.25
            or any(
                count >= 4
                for count in counts.values()
            )
        ),

        "most_repeated_lines": [
            {
                "text": text,
                "count": count
            }
            for text, count in counts.most_common(5)
            if count > 1
        ]
    }


def process_region(client, image, region):

    region_id = region["id"]

    width, height = image.size

    x1, y1, x2, y2 = region["bbox"]

    pixel_bbox = (
        int(x1 * width),
        int(y1 * height),
        int(x2 * width),
        int(y2 * height)
    )

    crop = image.crop(pixel_bbox)

    region_dir = OUTPUT_DIR / region_id

    region_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    crop.save(region_dir / "input.png")

    print("\n" + "=" * 70)

    print("Region:", region_id)

    print("Description:", region["description"])

    print("Bounding box:", pixel_bbox)

    print("Image size:", crop.size)

    payload = {
        "model": MODEL_NAME,

        "messages": [
            {
                "role": "user",
                "content": PROMPT,
                "images": [encode_image(crop)]
            }
        ],

        "stream": False,

        "keep_alive": "5m",

        "options": {
            "temperature": 0.1,
            "seed": 42,
            "num_ctx": 4096,
            "num_predict": 512,
            "num_thread": 8,
            "num_gpu": 0,
            "repeat_penalty": 1.15,
            "repeat_last_n": 128
        }
    }

    print("Starting regional vision inference...")

    start = perf_counter()

    response = client.post(
        f"{OLLAMA_URL}/api/chat",
        json=payload
    )

    response.raise_for_status()

    raw_response = response.json()

    elapsed = perf_counter() - start

    text = (
        raw_response.get("message", {})
        .get("content", "")
        .strip()
    )

    repetition = detect_repetition(text)

    generation_duration = (
        raw_response.get("eval_duration", 0)
        / 1e9
    )

    generated_tokens = raw_response.get(
        "eval_count", 0
    )

    speed = (
        generated_tokens / generation_duration
        if generation_duration > 0
        else 0
    )

    result = {
        "page_id": PAGE_ID,

        "region_id": region_id,

        "description": region["description"],

        "model": MODEL_NAME,

        "crop_bbox": list(pixel_bbox),

        "image_width": crop.width,

        "image_height": crop.height,

        "raw_text": text,

        "character_count": len(text),

        "word_count": len(text.split()),

        "illegible_markers": (
            text.upper().count("[ILLEGIBLE]")
        ),

        "processing_time_seconds": round(
            elapsed, 2
        ),

        "generated_tokens": generated_tokens,

        "tokens_per_second": round(speed, 2),

        "done_reason": raw_response.get(
            "done_reason"
        ),

        "repetition_analysis": repetition,

        "requires_verification": True,

        "average_confidence": None
    }

    (region_dir / "raw_text.txt").write_text(
        text,
        encoding="utf-8"
    )

    with (
        region_dir / "ocr_result.json"
    ).open("w", encoding="utf-8") as file:

        json.dump(
            result,
            file,
            indent=4,
            ensure_ascii=False
        )

    with (
        region_dir / "ollama_response.json"
    ).open("w", encoding="utf-8") as file:

        json.dump(
            raw_response,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\nEXTRACTED TEXT")
    print("-" * 70)

    print(text or "[EMPTY OUTPUT]")

    print("\nREGION METRICS")
    print("-" * 70)

    print("Characters:", len(text))

    print("Generated tokens:", generated_tokens)

    print("Processing time:", round(elapsed, 2))

    print("Tokens per second:", round(speed, 2))

    print("Completion reason:", result["done_reason"])

    print(
        "Duplicate line ratio:",
        f'{repetition["duplicate_ratio"]:.2%}'
    )

    print(
        "Repetition warning:",
        repetition["repetition_warning"]
    )

    return result


def main():

    print("=" * 70)
    print("QWEN REGIONAL VISION BENCHMARK")
    print("=" * 70)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    image = Image.open(
        INPUT_IMAGE
    ).convert("RGB")

    print("Original image size:", image.size)

    results = []
    failures = []

    start = perf_counter()

    with httpx.Client(timeout=1800.0) as client:

        try:

            for region in REGIONS:

                try:

                    result = process_region(
                        client, image, region
                    )

                    results.append(result)

                except Exception as error:

                    print(
                        "Region failed:",
                        region["id"],
                        str(error)
                    )

                    if isinstance(
                        error, httpx.HTTPStatusError
                    ):
                        print(error.response.text)

                    failures.append({
                        "region_id": region["id"],
                        "error": str(error)
                    })

        finally:

            # Explicitly unload model after benchmark.
            try:

                client.post(
                    f"{OLLAMA_URL}/api/generate",
                    json={
                        "model": MODEL_NAME,
                        "keep_alive": 0
                    },
                    timeout=30.0
                ).raise_for_status()

                print("\nModel unload requested.")

            except Exception as error:

                print(
                    "Model unload warning:",
                    str(error)
                )

    summary = {
        "model": MODEL_NAME,

        "successful_regions": len(results),

        "failed_regions": failures,

        "total_processing_time": round(
            perf_counter() - start, 2
        ),

        "results": results
    }

    with (
        OUTPUT_DIR / "benchmark_summary.json"
    ).open("w", encoding="utf-8") as file:

        json.dump(
            summary,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\n" + "=" * 70)
    print("REGIONAL BENCHMARK COMPLETED")
    print("=" * 70)

    for result in results:

        print(
            result["region_id"],
            "| Characters:",
            result["character_count"],
            "| Time:",
            result["processing_time_seconds"],
            "| Repetition:",
            result["repetition_analysis"][
                "repetition_warning"
            ],
            "| Done:",
            result["done_reason"]
        )

    print("Successful regions:", len(results))

    print("Failed regions:", len(failures))

    print("Output directory:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
