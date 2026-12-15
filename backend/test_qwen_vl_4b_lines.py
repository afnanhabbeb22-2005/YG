
import test_qwen_vl_lines as engine


# Use the larger vision-language model.
engine.MODEL = "qwen3-vl:4b-instruct"


# Preserve all previous 2B benchmark results.
engine.OUTPUT_DIR = (
    engine.PAGE_RESULTS /
    "qwen_vl_4b_lines"
)


if __name__ == "__main__":

    print("=" * 70)
    print("QWEN3-VL 4B LINE-LEVEL BENCHMARK")
    print("=" * 70)

    print("Model:", engine.MODEL)
    print("Output directory:", engine.OUTPUT_DIR)

    engine.main()
