"""Run in the existing Windows PaddleOCR environment from backend/."""
import json
import math
import statistics
from pathlib import Path
from time import perf_counter

import benchmark_ocr17_tesseract as common

ROOT = common.ROOT
PROJECT_ROOT = common.PROJECT_ROOT
MODEL_NAME = 'latin_PP-OCRv5_mobile_rec'
MODEL_DIR = PROJECT_ROOT / 'models' / 'paddleocr' / 'official_models' / MODEL_NAME
OUTPUT = ROOT / 'results' / common.DATASET_ID / 'paddle_printed'
BASELINE = common.OUTPUT / 'benchmark_result.json'


def recognize(model, image_path):
    results = list(model.predict(input=str(image_path), batch_size=1))
    if len(results) != 1:
        raise ValueError(f'Expected one recognition result, received {len(results)}')
    result = results[0]
    text = result['rec_text']
    if not isinstance(text, str):
        raise TypeError('rec_text is not a string')
    confidence = float(result['rec_score'])
    if not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError(f'Unexpected recognition confidence: {confidence}')
    return text.strip(), confidence


def verify_baseline(data, samples):
    baseline = json.loads(BASELINE.read_text(encoding='utf-8'))
    if baseline['dataset_id'] != common.DATASET_ID or baseline['source_commit'] != common.COMMIT:
        raise ValueError('Tesseract baseline provenance mismatch')
    rows = baseline['results']
    by_id = {r['sample_id']: r for r in rows}
    if len(rows) != len(samples) or len(by_id) != len(samples):
        raise ValueError('Baseline sample count mismatch')
    for s in samples:
        r = by_id[s['sample_id']]
        for key in ('image_sha256', 'reference_sha256'):
            if r[key] != s[key]:
                raise ValueError(f"Baseline checksum mismatch: {s['sample_id']}")
        if r['reference'] != s['reference_text']:
            raise ValueError(f"Baseline reference mismatch: {s['sample_id']}")
        # Confirm that the shared scoring functions reproduce the previous run.
        for key, value in common.score(r['reference'], r['prediction']).items():
            if r[key] != value:
                raise ValueError(f"Baseline score mismatch: {s['sample_id']} / {key}")
    return baseline


def show_metrics(title, metrics):
    print('\n' + title)
    for label, key in [('Strict CER', 'strict_cer'), ('Normalized CER', 'normalized_cer'),
                       ('Normalized WER', 'normalized_wer'), ('Convention-normalized CER', 'convention_normalized_cer')]:
        value = metrics[key]
        print(f'{label}: {value:.2%}' if value is not None else f'{label}: unavailable')
    for label, key in [('Reference regions', 'reference_regions'), ('Normalized reference characters', 'normalized_reference_characters'),
                       ('Reference words', 'reference_words'), ('Exact matches', 'exact_matches'),
                       ('Strict exact matches', 'strict_exact_matches'), ('Convention exact matches', 'convention_exact_matches'),
                       ('Failed regions', 'failed_regions'), ('Empty predictions', 'empty_predictions')]:
        print(f'{label}: {metrics[key]}')


def main():
    import paddle
    import paddleocr
    from paddleocr import TextRecognition

    data = json.loads(common.MANIFEST.read_text(encoding='utf-8'))
    samples = common.preflight(data)
    baseline = verify_baseline(data, samples)
    model_files = ('inference.json', 'inference.pdiparams', 'inference.yml')
    checksums = {name: common.digest(MODEL_DIR / name) for name in model_files}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    print('OCR17 XIX PADDLEOCR VALIDATION BENCHMARK', flush=True)
    print('All 360 image/reference checksums and Tesseract scores verified.', flush=True)
    print(f'PaddleOCR {paddleocr.__version__} | PaddlePaddle {paddle.__version__}', flush=True)
    print(f'Model: {MODEL_NAME} | CPU | 6 threads | recognition only | no external preprocessing', flush=True)
    start = perf_counter()
    model = TextRecognition(model_name=MODEL_NAME, model_dir=str(MODEL_DIR),
                            device='cpu', cpu_threads=6, enable_mkldnn=False)
    load_time = perf_counter() - start
    print(f'Model loaded: {load_time:.2f}s', flush=True)
    rows = []
    start = perf_counter()
    for i, sample in enumerate(samples, 1):
        t = perf_counter()
        error = None
        try:
            prediction, confidence = recognize(model, PROJECT_ROOT / sample['image_file'])
            status = 'success'
        except Exception as exc:
            prediction, confidence, status, error = '', None, 'failed', str(exc)
        elapsed = perf_counter() - t
        rows.append({
            'sample_id': sample['sample_id'], 'image_file': sample['image_file'],
            'image_sha256': sample['image_sha256'], 'reference_sha256': sample['reference_sha256'],
            'reference': sample['reference_text'], 'prediction': prediction,
            'short_reference': sample['short_reference'],
            'has_reference_division_marker': '¬' in sample['reference_text'],
            'status': status, 'error': error, 'processing_time_seconds': elapsed,
            'recognition_confidence': confidence,
            **common.score(sample['reference_text'], prediction),
        })
        if error:
            print(f"{sample['sample_id']}: {error}", flush=True)
        if i % 30 == 0 or i == len(samples):
            print(f'Processed {i}/{len(samples)}', flush=True)
        if i == 3 and all(r['status'] == 'failed' for r in rows):
            raise RuntimeError('First three samples failed; inspect errors above before continuing.')
    total_time = perf_counter() - start
    metrics = common.aggregate(rows)
    for key in ('strict_reference_characters', 'normalized_reference_characters', 'reference_words', 'convention_reference_characters'):
        if metrics[key] != baseline[key]:
            raise ValueError(f'Baseline denominator mismatch: {key}')
    short = common.aggregate([r for r in rows if r['short_reference']])
    other = common.aggregate([r for r in rows if not r['short_reference']])
    scores = [r['recognition_confidence'] for r in rows if r['recognition_confidence'] is not None]
    mean_score = statistics.mean(scores) if scores else None
    summary = {
        'dataset_id': common.DATASET_ID, 'source_commit': common.COMMIT,
        'engine': 'paddleocr', 'paddleocr_version': paddleocr.__version__,
        'paddlepaddle_version': paddle.__version__, 'model_name': MODEL_NAME,
        'model_file_sha256': checksums, 'device': 'cpu', 'cpu_threads': 6,
        'enable_mkldnn': False, 'text_detection': False, 'batch_size': 1,
        'preprocessing': 'none', 'model_loading_time_seconds': load_time,
        'processing_time_seconds': total_time, 'combined_measured_time_seconds': load_time + total_time,
        'timing_note': 'One persistent model, one crop per call; includes scoring overhead, excludes preflight and model loading.',
        'mean_model_confidence': mean_score, 'confidence_calibrated': False,
        'convention_normalization': baseline['convention_normalization'],
        'training_overlap_verified': False, 'local_human_verification_completed': False,
        'full_page_validation': False, 'production_approved': False,
        **metrics, 'short_reference_subset': short, 'other_reference_subset': other,
        'results': rows,
    }
    (OUTPUT / 'benchmark_result.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    (OUTPUT / 'reference_comparison.txt').write_text('\n\n'.join(
        f"{r['sample_id']}\nGT: {r['reference']}\nOCR: {r['prediction']}\nConfidence (0-1): {r['recognition_confidence']}\nStatus: {r['status']}\nCER: {r['normalized_cer']:.2%}"
        for r in rows), encoding='utf-8')
    show_metrics('OCR17 PADDLEOCR BENCHMARK COMPLETED', metrics)
    print(f"Short reference CER: {short['normalized_cer']:.2%}")
    print(f"Other reference CER: {other['normalized_cer']:.2%}")
    print(f'Mean confidence: {mean_score:.2%}' if mean_score is not None else 'Mean confidence: unavailable')
    print(f'Model loading time: {load_time:.2f} seconds')
    print(f'Processing time: {total_time:.2f} seconds')
    print('\nTESSERACT VS PADDLEOCR (identical reference inputs)')
    for key in ('strict_cer', 'normalized_cer', 'normalized_wer', 'convention_normalized_cer'):
        print(f'{key}: Tesseract {baseline[key]:.2%} | PaddleOCR {metrics[key]:.2%}')
    print(f"Exact matches: Tesseract {baseline['exact_matches']} | PaddleOCR {metrics['exact_matches']}")
    print('Output:', OUTPUT)


if __name__ == '__main__':
    main()
