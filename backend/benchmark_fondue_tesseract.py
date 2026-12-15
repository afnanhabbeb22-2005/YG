"""FoNDUE Spanish printed-line benchmark. Run in the project backend."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from time import perf_counter
from collections import Counter
import benchmark_tesseract_printed as engine
from benchmark_ocr17_tesseract import score, aggregate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ROOT = PROJECT_ROOT / 'datasets/historical_benchmark/independent_validation'
MANIFEST = ROOT / 'metadata/SPA_VAL_001/line_manifest_repaired.json'
ORIGINAL = MANIFEST.with_name('line_manifest.json')
TREE = '7a8f90bc654bf4ca6d7cd7ee5a03623a42bbc70d'
LANGUAGES = ('spa', 'spa_old', 'spa+spa_old')
EXPECTED_REPAIRS = {f'Moreno_026_7_{i:03}' for i in range(32,43)}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_manifest(data, original):
    if data['dataset_id'] != 'SPA_VAL_001' or data['source_tree_sha'] != TREE:
        raise ValueError('Wrong dataset or source tree')
    old = {s['sample_id']: s for s in original['samples']}
    new = {s['sample_id']: s for s in data['samples']}
    if len(data['samples']) != 1159 or len(original['samples']) != 1159 or len(new) != 1159 or old.keys() != new.keys():
        raise ValueError('Manifest sample IDs or counts differ')
    if {k for k in old if old[k] != new[k]} != EXPECTED_REPAIRS:
        raise ValueError('Unexpected modified samples')
    for k, s in new.items():
        for field in ('reference_text','reference_sha256','reference_file','language_group','page_id','annotation_id','source_image','source_xml'):
            if old[k][field] != s[field]:
                raise ValueError(f'Changed reference or provenance: {k}, {field}')
        if k in EXPECTED_REPAIRS and (not s.get('geometry_repaired') or s['image_sha256'] == old[k]['image_sha256']):
            raise ValueError(f'Missing geometry repair: {k}')
    if Counter(s['language_group'] for s in new.values()) != {'spanish_candidate':950,'catalan_or_mixed':209}:
        raise ValueError('Unexpected language groups')
    samples = [s for s in data['samples'] if s['language_group']=='spanish_candidate']
    if len({s['page_id'] for s in samples}) != 14:
        raise ValueError('Unexpected page count')
    return samples


def recognize(image, language):
    result = subprocess.run([str(engine.TESSERACT_EXE), str(image), 'stdout',
        '--tessdata-dir', str(engine.TESSDATA_DIR), '-l', language, '--oem','1','--psm','7'],
        capture_output=True, encoding='utf-8', errors='strict', timeout=120)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f'Exit code {result.returncode}')
    return result.stdout.strip()


def print_metrics(label, metrics):
    print(label, '| samples:', metrics['reference_regions'], end='')
    for name,key in [('CER','normalized_cer'),('WER','normalized_wer')]:
        v=metrics[key]
        print(f' | {name}: {v:.2%}' if v is not None else f' | {name}: n/a',end='')
    print(f" | exact: {metrics['exact_matches']}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=LANGUAGES, default='spa')
    args=parser.parse_args()
    lang=args.language
    data=json.loads(MANIFEST.read_text(encoding='utf-8-sig'))
    original=json.loads(ORIGINAL.read_text(encoding='utf-8-sig'))
    if digest(ORIGINAL)!=data['original_manifest_sha256']:
        raise ValueError('Original manifest checksum mismatch')
    samples=validate_manifest(data,original)
    model_paths=[engine.TESSDATA_DIR / f'{code}.traineddata' for code in lang.split('+')]
    for path in [engine.TESSERACT_EXE,*model_paths]:
        if not path.is_file():
            raise FileNotFoundError(path)
    for s in samples:
        image,ref=(PROJECT_ROOT/s[k] for k in ('image_file','reference_file'))
        if digest(image)!=s['image_sha256'] or digest(ref)!=s['reference_sha256']:
            raise ValueError(f"Input checksum mismatch: {s['sample_id']}")
        if ref.read_text(encoding='utf-8-sig').strip()!=s['reference_text']:
            raise ValueError(f"Reference text mismatch: {s['sample_id']}")
    version=subprocess.run([str(engine.TESSERACT_EXE),'--version'],capture_output=True,encoding='utf-8',errors='replace',check=True).stdout.splitlines()[0]
    model_hashes={p.name:digest(p) for p in model_paths}
    print('FONDUE SPANISH TESSERACT VALIDATION BENCHMARK',flush=True)
    print(f'{version} | {lang} | OEM 1 | PSM 7 | no external preprocessing',flush=True)
    print('All 950 selected image/reference checksums verified. 11 repaired samples included.',flush=True)
    output=ROOT/'results'/'SPA_VAL_001'/('tesseract_'+lang.replace('+','_plus_'))
    output.mkdir(parents=True,exist_ok=True)
    rows=[]
    start=perf_counter()
    for i,s in enumerate(samples,1):
        t=perf_counter()
        error=None
        try:
            prediction=recognize(PROJECT_ROOT/s['image_file'],lang)
            status='success'
        except Exception as exc:
            prediction,status,error='','failed',str(exc)
        ref=s['reference_text']
        row={k:s[k] for k in ('sample_id','page_id','annotation_id','language_group','image_file','image_sha256','reference_file','reference_sha256','bbox','source_image','source_xml')}
        row.update(reference=ref,prediction=prediction,status=status,error=error,
                   geometry_repaired=bool(s.get('geometry_repaired')),
                   document_group=s['page_id'].rsplit('_',1)[0],
                   short_reference=len(engine.normalize_text(ref))<5,
                   processing_time_seconds=perf_counter()-t,**score(ref,prediction))
        rows.append(row)
        if error: print(f"{s['sample_id']}: {error}",flush=True)
        if i%50==0 or i==len(samples): print(f'Processed {i}/{len(samples)}',flush=True)
    elapsed=perf_counter()-start
    metrics=aggregate(rows)
    groups={g:aggregate([r for r in rows if r['document_group']==g]) for g in sorted({r['document_group'] for r in rows})}
    repaired=aggregate([r for r in rows if r['geometry_repaired']])
    unchanged=aggregate([r for r in rows if not r['geometry_repaired']])
    summary={'dataset_id':'SPA_VAL_001','source_tree_sha':TREE,'manifest_sha256':digest(MANIFEST),
             'engine':'tesseract','engine_version':version,'language':lang,'oem':1,'psm':7,
             'model_sha256':model_hashes,'model_collection':'tesseract_best','preprocessing':'none beyond prepared crops',
             'language_group':'spanish_candidate','excluded_catalan_or_mixed':209,'reference_pages':14,
             'training_overlap_verified':False,'language_verified':False,'alignment_verified':False,
             'production_approved':False,'full_page_validation':False,'processing_time_seconds':elapsed,
             'timing_note':'Separate subprocess per crop; includes scoring overhead; excludes preflight.',
             **metrics,'document_groups':groups,'repaired_subset':repaired,'unchanged_subset':unchanged,
             'short_reference_subset':aggregate([r for r in rows if r['short_reference']]),'results':rows}
    (output/'benchmark_result.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    (output/'reference_comparison.txt').write_text('\n\n'.join(f"{r['sample_id']}\nGT: {r['reference']}\nOCR: {r['prediction']}\nStatus: {r['status']}\nNormalized character errors: {r['normalized_character_errors']}" for r in rows),encoding='utf-8')
    print('\nFONDUE SPANISH TESSERACT BENCHMARK COMPLETED')
    print('Language:',lang)
    for key in ('reference_regions','strict_reference_characters','normalized_reference_characters','reference_words','strict_cer','normalized_cer','normalized_wer','exact_matches','failed_regions','empty_predictions'):
        value=metrics[key]
        print(f'{key}: {value:.2%}' if key.endswith(('_cer','_wer')) and value is not None else f'{key}: {value}')
    for group,m in groups.items(): print_metrics(group,m)
    print_metrics('Repaired subset',repaired)
    print_metrics('Unchanged subset',unchanged)
    print_metrics('Short reference subset',summary['short_reference_subset'])
    print(f'Processing time: {elapsed:.2f} seconds')
    print('Output:',output)


if __name__=='__main__':
    main()
