
import test_qwen_vl_regions as engine


# Override the existing model configuration.
engine.MODEL_NAME = "qwen3-vl:4b-instruct"


# Separate output directory to preserve 2B results.
engine.OUTPUT_DIR = (
    engine.STORAGE_ROOT /
    "ocr_results" /
    engine.PAGE_ID /
    "qwen_vl_4b_regions"
)


if __name__ == "__main__":

    print("=" * 70)
    print("QWEN3-VL 4B REGIONAL BENCHMARK")
    print("=" * 70)

    print("Model:", engine.MODEL_NAME)
    print("Output:", engine.OUTPUT_DIR)

    engine.main()
