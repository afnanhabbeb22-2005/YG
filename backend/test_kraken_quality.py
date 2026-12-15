
import json
from pathlib import Path
from collections import Counter


PROJECT_ROOT = Path(__file__).resolve().parent.parent

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"

RESULT_PATH = (
    PROJECT_ROOT /
    "storage" /
    "ocr_results" /
    PAGE_ID /
    "kraken" /
    "recognition" /
    "ocr_result.json"
)


def main():

    with RESULT_PATH.open(
        "r", encoding="utf-8"
    ) as file:

        result = json.load(file)

    lines = result["lines"]

    confidence_groups = Counter()

    for line in lines:

        confidence = line["confidence"]

        if confidence >= 0.95:
            confidence_groups["95-100%"] += 1

        elif confidence >= 0.90:
            confidence_groups["90-95%"] += 1

        elif confidence >= 0.80:
            confidence_groups["80-90%"] += 1

        elif confidence >= 0.60:
            confidence_groups["60-80%"] += 1

        else:
            confidence_groups["Below 60%"] += 1

    print("=" * 70)
    print("KRAKEN TRANSCRIPTION QUALITY ANALYSIS")
    print("=" * 70)

    print("Total lines:", len(lines))

    print("\nCONFIDENCE DISTRIBUTION")
    print("-" * 70)

    for group in [
        "95-100%",
        "90-95%",
        "80-90%",
        "60-80%",
        "Below 60%"
    ]:

        count = confidence_groups[group]

        percentage = (
            count / len(lines) * 100
            if lines else 0
        )

        print(
            f"{group:<15}: "
            f"{count:>3} lines "
            f"({percentage:.2f}%)"
        )

    print("\nCOMPLETE TRANSCRIPTION")
    print("-" * 70)

    for line in lines:

        print(
            f'[{line["line_number"]:03d}] '
            f'[{line["confidence"]:.2%}] '
            f'{line["text"]}'
        )

    print("\nLOW CONFIDENCE LINES")
    print("-" * 70)

    review_lines = [
        line for line in lines
        if line["review_required"]
    ]

    for line in review_lines:

        print(
            f'Line {line["line_number"]}: '
            f'{line["confidence"]:.2%}'
        )

        print("Text:", line["text"])
        print()

    print("\nTEN LOWEST CONFIDENCE LINES")
    print("-" * 70)

    for line in sorted(
        lines,
        key=lambda item: item["confidence"]
    )[:10]:

        print(
            f'[{line["line_number"]:03d}] '
            f'[{line["confidence"]:.2%}] '
            f'{line["text"]}'
        )

    print("\nQUALITY ANALYSIS COMPLETED")
    print("=" * 70)


if __name__ == "__main__":
    main()
