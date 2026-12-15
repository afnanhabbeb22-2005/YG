"""OCR17 XIX printed recognition benchmark; run from the project's backend."""
import hashlib
import json
import subprocess
from pathlib import Path
from time import perf_counter

import benchmark_tesseract_printed as engine

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ROOT = PROJECT_ROOT / 'datasets' / 'historical_benchmark' / 'independent_validation'
DATASET_ID = 'FRA_VAL_002'
MANIFEST = ROOT / 'metadata' / DATASET_ID / 'dataset_manifest.json'
OUTPUT = ROOT / 'results' / DATASET_ID / 'tesseract_printed'
COMMIT = '98133010d957cfaa1eeadb28be9da6f37e96c9f2'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def convention_normalize(text):
    # Map only a trailing annotation marker to a normal hyphen.
    # The existing normalizer removes trailing hyphens on both sides.
    text = text.rstrip()
    if text.endswith('¬'):
        text = text[:-1] + '-'
    return engine.normalize_text(text)


def score(reference, prediction):
    sr, sp = map(engine.normalize_strict, (reference, prediction))
    nr, np = map(engine.normalize_text, (reference, prediction))
    cr, cp = map(convention_normalize, (reference, prediction))
    return {
        'strict_reference_characters': len(sr),
        'strict_character_errors': engine.edit_distance(sr, sp),
        'normalized_reference_characters': len(nr),
        'normalized_character_errors': engine.edit_distance(nr, np),
        'reference_words': len(nr.split()),
        'word_errors': engine.edit_distance(nr.split(), np.split()),
        'convention_reference_characters': len(cr),
        'convention_character_errors': engine.edit_distance(cr, cp),
        'exact_match': nr == np,
        'strict_exact_match': sr == sp,
        'convention_exact_match': cr == cp,
        'normalized_cer': engine.edit_distance(nr, np) / len(nr) if nr else None,
    }


def aggregate(rows):
    keys = ('strict_reference_characters', 'strict_character_errors',
            'normalized_reference_characters', 'normalized_character_errors',
            'reference_words', 'word_errors', 'convention_reference_characters',
            'convention_character_errors')
    totals = {key: sum(row[key] for row in rows) for key in keys}
    def ratio(a, b):
        return totals[a] / totals[b] if totals[b] else None
    return {
        **totals,
        'reference_regions': len(rows),
        'strict_cer': ratio('strict_character_errors', 'strict_reference_characters'),
        'normalized_cer': ratio('normalized_character_errors', 'normalized_reference_characters'),
        'normalized_wer': ratio('word_errors', 'reference_words'),
        'convention_normalized_cer': ratio('convention_character_errors', 'convention_reference_characters'),
        'exact_matches': sum(row['exact_match'] for row in rows),
        'strict_exact_matches': sum(row['strict_exact_match'] for row in rows),
        'convention_exact_matches': sum(row['convention_exact_match'] for row in rows),
        'failed_regions': sum(row['status'] == 'failed' for row in rows),
        'empty_predictions': sum(not row['prediction'].strip() for row in rows),
    }


def recognize(image_path):
    command = [str(engine.TESSERACT_EXE), str(image_path), 'stdout',
               '--tessdata-dir', str(engine.TESSDATA_DIR), '-l', 'fra',
               '--oem', '1', '--psm', '7']
    result = subprocess.run(command, capture_output=True, encoding='utf-8',
                            errors='strict', timeout=120)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.strip()


def preflight(data):
    if data['dataset_id'] != DATASET_ID or data['source_commit'] != COMMIT:
        raise ValueError('Dataset provenance mismatch')
    samples = data['samples']
    if len(samples) != 360 or len({s['sample_id'] for s in samples}) != 360:
        raise ValueError('Expected 360 unique samples')
    for path in (engine.TESSERACT_EXE, engine.TESSDATA_DIR / 'fra.traineddata'):
        if not path.is_file():
            raise FileNotFoundError(path)
    for sample in samples:
        image = PROJECT_ROOT / sample['image_file']
        reference = PROJECT_ROOT / sample['reference_file']
        if digest(image) != sample['image_sha256'] or digest(reference) != sample['reference_sha256']:
            raise ValueError(f"File checksum mismatch: {sample['sample_id']}")
        if reference.read_text(encoding='utf-8-sig').strip() != sample['reference_text']:
            raise ValueError(f"Reference text mismatch: {sample['sample_id']}")
        if engine.normalize_text(sample['reference_text']) != sample['normalized_reference']:
            raise ValueError(f"Normalization mismatch: {sample['sample_id']}")
    return samples


def main():
    data = json.loads(MANIFEST.read_text(encoding='utf-8'))
    samples = preflight(data)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    print('OCR17 XIX TESSERACT VALIDATION BENCHMARK', flush=True)
    print('All 360 image and reference checksums verified.', flush=True)
    print('French | OEM 1 | PSM 7 | no external preprocessing', flush=True)
    rows = []
    start = perf_counter()
    for index, sample in enumerate(samples, 1):
        t = perf_counter()
        error = None
        try:
            prediction = recognize(PROJECT_ROOT / sample['image_file'])
            status = 'success'
        except Exception as exc:
            prediction, status, error = '', 'failed', str(exc)
        row = {
            'sample_id': sample['sample_id'], 'image_file': sample['image_file'],
            'image_sha256': sample['image_sha256'], 'reference_sha256': sample['reference_sha256'],
            'reference': sample['reference_text'], 'prediction': prediction,
            'short_reference': sample['short_reference'],
            'has_reference_division_marker': '¬' in sample['reference_text'],
            'status': status, 'error': error, 'processing_time_seconds': perf_counter() - t,
            **score(sample['reference_text'], prediction),
        }
        rows.append(row)
        if error:
            print(f"{sample['sample_id']}: {error}", flush=True)
        if index % 30 == 0 or index == len(samples):
            print(f'Processed {index}/{len(samples)}', flush=True)
    elapsed = perf_counter() - start
    metrics = aggregate(rows)
    for key in ('strict_reference_characters', 'normalized_reference_characters'):
        if metrics[key] != data[key]:
            raise ValueError(f'Unexpected denominator: {key}')
    if metrics['reference_words'] != data['normalized_reference_words']:
        raise ValueError('Unexpected word denominator')
    summary = {
        'dataset_id': DATASET_ID, 'source_commit': COMMIT, 'engine': 'tesseract',
        'language': 'fra', 'oem': 1, 'psm': 7, 'preprocessing': 'none',
        'model_collection': 'tesseract_best', 'model_sha256': digest(engine.TESSDATA_DIR / 'fra.traineddata'),
        'timing_note': 'Separate process per crop; includes scoring overhead, excludes preflight.',
        'processing_time_seconds': elapsed,
        'convention_normalization': 'Map terminal U+00AC to hyphen before existing normalization on both reference and prediction.',
        'training_overlap_verified': False, 'local_human_verification_completed': False,
        'full_page_validation': False, 'production_approved': False,
        **metrics,
        'short_reference_subset': aggregate([r for r in rows if r['short_reference']]),
        'other_reference_subset': aggregate([r for r in rows if not r['short_reference']]),
        'results': rows,
    }
    (OUTPUT / 'benchmark_result.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    (OUTPUT / 'reference_comparison.txt').write_text('\n\n'.join(
        f"{r['sample_id']}\nGT: {r['reference']}\nOCR: {r['prediction']}\nStatus: {r['status']}\nCER: {r['normalized_cer']:.2%}"
        for r in rows), encoding='utf-8')
    print('\nOCR17 TESSERACT BENCHMARK COMPLETED')
    print('Reference regions:', metrics['reference_regions'])
    print('Strict reference characters:', metrics['strict_reference_characters'])
    print('Normalized reference characters:', metrics['normalized_reference_characters'])
    print('Reference words:', metrics['reference_words'])
    for label, key in [('Strict CER','strict_cer'), ('Normalized CER','normalized_cer'),
                       ('Normalized WER','normalized_wer'), ('Convention-normalized CER','convention_normalized_cer')]:
        print(f'{label}: {metrics[key]:.2%}')
    print('Exact matches:', metrics['exact_matches'])
    print('Failed regions:', metrics['failed_regions'])
    print('Empty predictions:', metrics['empty_predictions'])
    print(f'Processing time: {elapsed:.2f} seconds')
    print('Output:', OUTPUT)


if __name__ == '__main__':
    main()
