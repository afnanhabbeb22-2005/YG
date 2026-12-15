
import json
import hashlib
import xml.etree.ElementTree as ET

from pathlib import Path

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASET_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark"
)

DOCUMENT_ID = "FRA_002"

SOURCE_DIR = (
    DATASET_DIR /
    "sources" /
    "timeus" /
    DOCUMENT_ID
)

IMAGE_PATH = SOURCE_DIR / "original.jpg"

XML_PATH = SOURCE_DIR / "ground_truth.xml"

OUTPUT_IMAGE = (
    DATASET_DIR /
    "images" /
    f"{DOCUMENT_ID}.png"
)

OUTPUT_TEXT = (
    DATASET_DIR /
    "ground_truth" /
    f"{DOCUMENT_ID}.txt"
)

OUTPUT_METADATA = (
    DATASET_DIR /
    "metadata" /
    f"{DOCUMENT_ID}.json"
)


def local_name(tag):

    return tag.split("}")[-1]


def sha256_file(path):

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def main():

    print("=" * 70)
    print("TIME US HISTORICAL DATASET IMPORT")
    print("=" * 70)

    if not IMAGE_PATH.is_file():
        raise FileNotFoundError(IMAGE_PATH)

    if not XML_PATH.is_file():
        raise FileNotFoundError(XML_PATH)

    # Preserve image resolution.
    with Image.open(IMAGE_PATH) as source:

        image = source.convert("RGB")

    print("Original image size:", image.size)

    # Parse the ALTO ground-truth annotation.
    tree = ET.parse(XML_PATH)

    root = tree.getroot()

    print("XML root:", root.tag)

    lines = []

    for element in root.iter():

        if local_name(element.tag) != "TextLine":
            continue

        words = []
        parts = []

        for child in element:

            tag = local_name(child.tag)

            if tag == "String":

                content = child.attrib.get(
                    "CONTENT", ""
                )

                words.append(content)
                parts.append(content)

            elif tag == "SP":

                parts.append(" ")

            elif tag == "HYP":

                parts.append(
                    child.attrib.get("CONTENT", "-")
                )

        # Preserve explicit spaces where available.
        has_spaces = any(
            local_name(child.tag) == "SP"
            for child in element
        )

        if has_spaces:
            text = "".join(parts).strip()
        else:
            text = " ".join(words).strip()

        if not text:
            continue

        lines.append({
            "line_number": len(lines) + 1,
            "line_id": element.attrib.get("ID"),
            "text": text,

            "hpos": element.attrib.get("HPOS"),
            "vpos": element.attrib.get("VPOS"),
            "width": element.attrib.get("WIDTH"),
            "height": element.attrib.get("HEIGHT")
        })

    if not lines:

        raise RuntimeError(
            "No ALTO transcription lines found. "
            "Inspect the XML annotation format."
        )

    transcription = "\n".join(
        line["text"]
        for line in lines
    )

    # Check annotation dimensions.
    xml_page = next(
        (
            element for element in root.iter()
            if local_name(element.tag) == "Page"
        ),
        None
    )

    annotation_size = None

    if xml_page is not None:

        annotation_size = {
            "width": xml_page.attrib.get("WIDTH"),
            "height": xml_page.attrib.get("HEIGHT")
        }

    # Export the benchmark image and text.
    image.save(OUTPUT_IMAGE)

    OUTPUT_TEXT.write_text(
        transcription,
        encoding="utf-8"
    )

    metadata = {
        "document_id": DOCUMENT_ID,

        "language": "fra",

        "year": 1858,

        "dataset": "TIME US",

        "collection": "cph_paris_tissage_1858",

        "source_repository":
            "https://github.com/HTR-United/timeuscorpus",

        "source_image": "PH 1858-102.jpg",

        "source_annotation": "PH 1858-102.xml",

        "annotation_format": "ALTO XML",

        "ground_truth_source":
            "Published dataset transcription",

        "image_width": image.width,

        "image_height": image.height,

        "annotation_size": annotation_size,

        "original_image_sha256":
            sha256_file(IMAGE_PATH),

        "annotation_sha256":
            sha256_file(XML_PATH),

        "total_lines": len(lines),

        "character_count": len(transcription),

        "word_count": len(transcription.split()),

        "alignment_verified": False,

        "training_overlap_verified": False,

        "lines": lines
    }

    OUTPUT_METADATA.write_text(
        json.dumps(
            metadata,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\nGROUND-TRUTH TRANSCRIPTION")
    print("-" * 70)

    for line in lines:

        print(
            f'[{line["line_number"]:03d}] '
            f'{line["text"]}'
        )

    print("\n" + "=" * 70)
    print("DATASET SAMPLE IMPORT COMPLETED")
    print("=" * 70)

    print("Document ID:", DOCUMENT_ID)
    print("Image dimensions:", image.size)
    print("Annotation dimensions:", annotation_size)
    print("Transcribed lines:", len(lines))
    print("Characters:", len(transcription))
    print("Words:", len(transcription.split()))

    print("\nGenerated files:")
    print("Image:", OUTPUT_IMAGE)
    print("Ground truth:", OUTPUT_TEXT)
    print("Metadata:", OUTPUT_METADATA)

    print("=" * 70)


if __name__ == "__main__":
    main()
