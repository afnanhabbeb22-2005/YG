
import json
import xml.etree.ElementTree as ET

from pathlib import Path
from collections import Counter

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent

ROOT = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark" /
    "independent_validation"
)

SOURCE_DIR = (
    ROOT / "sources" / "fondue_spanish" / "test"
)

OUTPUT_DIR = ROOT / "metadata" / "SPA_VAL_001"


def tag_name(element):
    return element.tag.split("}")[-1]


def find_all(element, name):
    return [
        item for item in element.iter()
        if tag_name(item) == name
    ]


def direct_children(element, name):
    return [
        item for item in element
        if tag_name(item) == name
    ]


def extract_line_text(line):

    # PAGE XML transcription.
    equivalents = direct_children(line, "TextEquiv")

    if equivalents:

        equivalents.sort(
            key=lambda item: (
                int(item.get("index"))
                if (item.get("index") or "").isdigit()
                else 9999
            )
        )

        for equivalent in equivalents:

            unicode_nodes = find_all(
                equivalent, "Unicode"
            )

            for node in unicode_nodes:

                text = "".join(
                    node.itertext()
                ).strip()

                if text:
                    return text

    # ALTO XML transcription.
    strings = find_all(line, "String")

    if strings:

        return " ".join(
            item.get("CONTENT", "")
            for item in strings
        ).strip()

    return ""


def get_language_metadata(root):

    values = set()

    for element in root.iter():

        for key, value in element.attrib.items():

            name = key.split("}")[-1].lower()

            if name in {
                "language",
                "lang",
                "primarylanguage",
                "secondarylanguage"
            }:

                values.add(value)

    return sorted(values)


def inspect_page(xml_path):

    root = ET.parse(xml_path).getroot()

    page_id = xml_path.stem

    root_name = tag_name(root)

    if root_name == "PcGts":
        xml_format = "PAGE XML"

    elif root_name.lower() == "alto":
        xml_format = "ALTO XML"

    else:
        xml_format = "Unknown"

    images = [
        path for path in SOURCE_DIR.glob(
            f"{page_id}.*"
        )
        if path.suffix.lower() in {
            ".jpg", ".jpeg", ".png"
        }
    ]

    if len(images) != 1:

        raise RuntimeError(
            f"Expected one image for {page_id}"
        )

    image_path = images[0]

    with Image.open(image_path) as image:

        image_width, image_height = image.size

        image.verify()

    pages = find_all(root, "Page")

    page_attributes = (
        pages[0].attrib if pages else {}
    )

    xml_width = (
        page_attributes.get("imageWidth")
        or page_attributes.get("WIDTH")
    )

    xml_height = (
        page_attributes.get("imageHeight")
        or page_attributes.get("HEIGHT")
    )

    dimensions_match = None

    if xml_width and xml_height:

        dimensions_match = (
            float(xml_width) == image_width
            and float(xml_height) == image_height
        )

    regions = find_all(root, "TextRegion")

    if not regions:
        regions = find_all(root, "TextBlock")

    lines = find_all(root, "TextLine")

    text_lines = []

    polygon_count = 0

    baseline_count = 0

    bbox_count = 0

    alternative_count = 0

    for line in lines:

        text = extract_line_text(line)

        coords = (
            direct_children(line, "Coords")
            or find_all(line, "Polygon")
        )

        baselines = find_all(line, "Baseline")

        has_polygon = bool(coords)

        has_baseline = bool(
            baselines or line.get("BASELINE")
        )

        has_bbox = all(
            line.get(key) is not None
            for key in [
                "HPOS", "VPOS", "WIDTH", "HEIGHT"
            ]
        )

        polygon_count += int(has_polygon)

        baseline_count += int(has_baseline)

        bbox_count += int(has_bbox)

        alternative_count += int(
            len(direct_children(
                line, "TextEquiv"
            )) > 1
        )

        if text:

            text_lines.append({
                "line_id": line.get("id") or line.get("ID"),
                "text": text
            })

    languages = get_language_metadata(root)

    info = {
        "page_id": page_id,

        "image_file": image_path.name,

        "xml_file": xml_path.name,

        "xml_format": xml_format,

        "root_tag": root.tag,

        "image_width": image_width,

        "image_height": image_height,

        "xml_width": xml_width,

        "xml_height": xml_height,

        "dimensions_match": dimensions_match,

        "text_regions": len(regions),

        "text_lines": len(lines),

        "lines_with_transcription": len(text_lines),

        "empty_transcription_lines":
            len(lines) - len(text_lines),

        "lines_with_polygons": polygon_count,

        "lines_with_baselines": baseline_count,

        "lines_with_bounding_boxes": bbox_count,

        "lines_with_alternative_transcriptions":
            alternative_count,

        "reference_characters": sum(
            len(item["text"]) for item in text_lines
        ),

        "reference_words": sum(
            len(item["text"].split())
            for item in text_lines
        ),

        "language_metadata": languages,

        "sample_transcriptions": text_lines[:3]
    }

    print("\n" + "=" * 65)

    print("Page:", page_id)

    print("XML format:", xml_format)

    print("Root:", root.tag)

    print(
        "Image dimensions:",
        f"{image_width} x {image_height}"
    )

    print("XML dimensions:", xml_width, xml_height)

    print("Dimensions match:", dimensions_match)

    print("Text regions:", len(regions))

    print("Text lines:", len(lines))

    print("Transcribed lines:", len(text_lines))

    print("Lines with polygons:", polygon_count)

    print("Lines with baselines:", baseline_count)

    print("Lines with bounding boxes:", bbox_count)

    print("Language metadata:", languages or "Not specified")

    print("\nSample transcriptions:")

    for item in text_lines[:3]:

        print(
            item["line_id"],
            "|",
            item["text"]
        )

    return info


def main():

    OUTPUT_DIR.mkdir(
        parents=True, exist_ok=True
    )

    xml_files = sorted(
        SOURCE_DIR.glob("*.xml")
    )

    if len(xml_files) != 18:

        raise RuntimeError(
            f"Expected 18 XML files, found {len(xml_files)}"
        )

    print("=" * 75)
    print("FONDUE SPANISH XML INSPECTION")
    print("=" * 75)

    results = [
        inspect_page(path)
        for path in xml_files
    ]

    summary = {
        "dataset_id": "SPA_VAL_001",

        "total_pages": len(results),

        "xml_formats": dict(Counter(
            item["xml_format"]
            for item in results
        )),

        "matching_page_dimensions": sum(
            item["dimensions_match"] is True
            for item in results
        ),

        "mismatched_page_dimensions": sum(
            item["dimensions_match"] is False
            for item in results
        ),

        "unknown_page_dimensions": sum(
            item["dimensions_match"] is None
            for item in results
        ),

        "total_text_regions": sum(
            item["text_regions"]
            for item in results
        ),

        "total_text_lines": sum(
            item["text_lines"]
            for item in results
        ),

        "total_transcribed_lines": sum(
            item["lines_with_transcription"]
            for item in results
        ),

        "total_polygon_lines": sum(
            item["lines_with_polygons"]
            for item in results
        ),

        "total_baseline_lines": sum(
            item["lines_with_baselines"]
            for item in results
        ),

        "total_bbox_lines": sum(
            item["lines_with_bounding_boxes"]
            for item in results
        ),

        "total_reference_characters": sum(
            item["reference_characters"]
            for item in results
        ),

        "total_reference_words": sum(
            item["reference_words"]
            for item in results
        ),

        "language_verified": False,

        "alignment_verified": False,

        "training_overlap_verified": False,

        "pages": results
    }

    output_path = OUTPUT_DIR / "xml_inspection.json"

    output_path.write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 75)

    print("SPANISH XML INSPECTION COMPLETED")

    print("=" * 75)

    for key, value in summary.items():

        if key != "pages":

            print(
                key.replace("_", " ").capitalize(),
                ":",
                value
            )

    print("Output:", output_path)

    print("=" * 75)


if __name__ == "__main__":
    main()
