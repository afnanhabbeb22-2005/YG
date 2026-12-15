
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


PROJECT_ROOT = Path(__file__).resolve().parent.parent

STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"

INPUT_IMAGE = (
    STORAGE_ROOT /
    "cropped" /
    PAGE_ID /
    "region_001.png"
)

RESULT_PATH = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID /
    "kraken" /
    "recognition" /
    "ocr_result.json"
)

OUTPUT_DIR = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID /
    "kraken" /
    "line_inspection"
)


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    image = Image.open(INPUT_IMAGE).convert("RGB")

    with RESULT_PATH.open("r", encoding="utf-8") as file:
        result = json.load(file)

    lines = result["lines"]

    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        18
    )

    inspected = []

    print("=" * 65)
    print("KRAKEN TEXT LINE INSPECTION")
    print("=" * 65)

    for line in lines:

        boundary = line["boundary"]

        if len(boundary) < 3:
            continue

        number = line["line_number"]

        x1 = max(0, min(p[0] for p in boundary) - 5)
        y1 = max(0, min(p[1] for p in boundary) - 5)

        x2 = min(image.width, max(p[0] for p in boundary) + 5)
        y2 = min(image.height, max(p[1] for p in boundary) + 5)

        if x2 <= x1 or y2 <= y1:
            continue

        crop = image.crop((x1, y1, x2, y2))

        crop_path = OUTPUT_DIR / f"line_{number:03d}.png"

        crop.save(crop_path)

        inspected.append({
            "line_number": number,
            "text": line["text"],
            "confidence": line["confidence"],
            "width": crop.width,
            "height": crop.height,
            "image": crop_path.name
        })

        print(
            f'Line {number:03d} | '
            f'{line["confidence"]:.2%} | '
            f'{crop.width}x{crop.height} | '
            f'{line["text"]}'
        )

    # Select representative lines from different
    # confidence ranges and page positions.
    ordered = sorted(
        inspected,
        key=lambda item: item["confidence"]
    )

    selected = (
        ordered[:5] +
        ordered[-5:] +
        inspected[:5] +
        inspected[25:30]
    )

    selected = list({
        item["line_number"]: item
        for item in selected
    }.values())

    selected.sort(
        key=lambda item: item["line_number"]
    )

    # Create a visual comparison sheet
    panels = []

    for item in selected:

        crop = Image.open(
            OUTPUT_DIR / item["image"]
        ).convert("RGB")

        max_width = 1400

        scale = min(
            2.0,
            max_width / crop.width
        )

        crop = crop.resize(
            (
                max(1, int(crop.width * scale)),
                max(1, int(crop.height * scale))
            ),
            Image.Resampling.LANCZOS
        )

        title = (
            f'Line {item["line_number"]:03d} | '
            f'Confidence: {item["confidence"]:.2%}'
        )

        # Wrap recognized text for inspection.
        words = item["text"].split()
        wrapped = []
        current = ""

        for word in words:

            candidate = (
                current + " " + word
            ).strip()

            if font.getlength(candidate) > 1380 and current:
                wrapped.append(current)
                current = word
            else:
                current = candidate

        if current:
            wrapped.append(current)

        panel_height = (
            85 + crop.height + len(wrapped) * 25
        )

        panel = Image.new(
            "RGB",
            (1440, panel_height),
            "white"
        )

        draw = ImageDraw.Draw(panel)

        draw.text(
            (20, 10),
            title,
            font=font,
            fill="black"
        )

        panel.paste(crop, (20, 40))

        text_y = 50 + crop.height

        for text in wrapped:

            draw.text(
                (20, text_y),
                text,
                font=font,
                fill=(150, 30, 30)
            )

            text_y += 25

        panels.append(panel)

    # Save comparison sheets in groups of five.
    for start in range(0, len(panels), 5):

        group = panels[start:start + 5]

        height = sum(
            panel.height + 10
            for panel in group
        )

        sheet = Image.new(
            "RGB",
            (1440, height),
            (220, 220, 220)
        )

        y = 0

        for panel in group:

            sheet.paste(panel, (0, y))

            y += panel.height + 10

        sheet.save(
            OUTPUT_DIR /
            f"comparison_{start // 5 + 1:02d}.png"
        )

    with (
        OUTPUT_DIR / "inspection_summary.json"
    ).open("w", encoding="utf-8") as file:

        json.dump(
            inspected,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\n" + "=" * 65)
    print("LINE INSPECTION COMPLETED")
    print("=" * 65)

    print("Generated line images:", len(inspected))
    print("Selected comparison lines:", len(selected))

    print(
        "Comparison sheets:",
        (len(panels) + 4) // 5
    )

    print("Output directory:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
