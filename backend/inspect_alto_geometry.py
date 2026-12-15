
import xml.etree.ElementTree as ET
import json

from pathlib import Path
from collections import Counter


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASET_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark"
)

XML_PATH = (
    DATASET_DIR /
    "sources" /
    "timeus" /
    "FRA_002" /
    "ground_truth.xml"
)

OUTPUT_PATH = (
    DATASET_DIR /
    "metadata" /
    "FRA_002_geometry_inspection.json"
)


def local_name(tag):
    return tag.split("}")[-1]


def main():

    if not XML_PATH.is_file():
        raise FileNotFoundError(XML_PATH)

    root = ET.parse(XML_PATH).getroot()

    print("=" * 70)
    print("ALTO BASELINE AND POLYGON INSPECTION")
    print("=" * 70)

    print("XML file:", XML_PATH)
    print("XML root:", root.tag)

    element_types = Counter(
        local_name(element.tag)
        for element in root.iter()
    )

    print("\nXML ELEMENT TYPES")
    print("-" * 70)

    for name, count in element_types.most_common():
        print(f"{name}: {count}")

    text_lines = [
        element
        for element in root.iter()
        if local_name(element.tag) == "TextLine"
    ]

    results = []

    for number, line in enumerate(
        text_lines, start=1
    ):

        baseline_attributes = {
            key: value
            for key, value in line.attrib.items()
            if "baseline" in key.lower()
        }

        baseline_elements = []

        polygons = []

        for child in line:

            tag = local_name(child.tag)

            if tag.lower() == "baseline":

                baseline_elements.append({
                    "attributes": dict(child.attrib),
                    "text": child.text
                })

            elif tag == "Shape":

                for shape in child.iter():

                    if local_name(shape.tag) == "Polygon":

                        polygons.append(
                            dict(shape.attrib)
                        )

            elif tag == "Polygon":

                polygons.append(
                    dict(child.attrib)
                )

        result = {
            "line_number": number,

            "annotation_id":
                line.attrib.get("ID"),

            "attributes":
                dict(line.attrib),

            "baseline_attributes":
                baseline_attributes,

            "baseline_elements":
                baseline_elements,

            "line_polygons":
                polygons,

            "has_baseline": bool(
                baseline_attributes
                or baseline_elements
            ),

            "has_polygon": bool(polygons)
        }

        results.append(result)

    print("\nSAMPLE LINE GEOMETRY")
    print("-" * 70)

    for item in results[:8]:

        print("\nLine:", item["line_number"])
        print("ID:", item["annotation_id"])

        print(
            "Attributes:",
            item["attributes"]
        )

        print(
            "Baseline attributes:",
            item["baseline_attributes"]
        )

        print(
            "Baseline elements:",
            item["baseline_elements"]
        )

        print(
            "Line polygons:",
            item["line_polygons"]
        )

    summary = {
        "document_id": "FRA_002",

        "total_text_lines": len(results),

        "lines_with_baselines": sum(
            item["has_baseline"]
            for item in results
        ),

        "lines_with_polygons": sum(
            item["has_polygon"]
            for item in results
        ),

        "lines_with_both": sum(
            item["has_baseline"]
            and item["has_polygon"]
            for item in results
        ),

        "element_types": dict(element_types),

        "lines": results
    }

    OUTPUT_PATH.write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 70)
    print("ALTO GEOMETRY INSPECTION COMPLETED")
    print("=" * 70)

    print(
        "Total text lines:",
        summary["total_text_lines"]
    )

    print(
        "Lines with baselines:",
        summary["lines_with_baselines"]
    )

    print(
        "Lines with polygons:",
        summary["lines_with_polygons"]
    )

    print(
        "Lines with both:",
        summary["lines_with_both"]
    )

    print("\nGenerated file:", OUTPUT_PATH)


if __name__ == "__main__":
    main()
