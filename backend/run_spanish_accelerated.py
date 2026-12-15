"""One-command FoNDUE Spanish printed OCR experiments. Run in backend with Paddle venv."""
import argparse
import hashlib
import json
import math
import os
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import benchmark_fondue_tesseract as fondue
from benchmark_ocr17_tesseract import score, aggregate
from benchmark_tesseract_printed import TESSERACT_EXE, TESSDATA_DIR

PROJECT = fondue.PROJECT_ROOT
ROOT = fondue.ROOT / 'results' / 'SPA_VAL_001'
OUT = ROOT / 'accelerated_spanish'
MODEL_NAME = 'latin_PP-OCRv5_mobile_rec'
MODEL = PROJECT / 'models/paddleocr/official_models' / MODEL_NAME


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


def row(base, text, status='success', error=None, **extra):
    result = {k: base[k] for k in ('sample_id','page_id','annotation_id','language_group',
              'image_file','image_sha256','reference_file','reference_sha256','bbox',
              'source_image','source_xml','reference','geometry_repaired','document_group','short_reference')}
    result.update(prediction=text, status=status, error=error, **extra)
    result.update(score(base['reference'], text))
    return result


def verify_rows(rows, samples):
    by_id = {r['sample_id']: r for r in rows}
    if len(rows) != len(samples) or len(by_id) != len(samples) or set(by_id) != {s['sample_id'] for s in samples}:
        raise ValueError('Sample IDs differ')
    ordered = []
    for s in samples:
        r = by_id[s['sample_id']]
        for k in ('image_file','image_sha256','reference_file','reference_sha256','page_id','annotation_id','language_group','bbox','source_image','source_xml'):
            if r[k] != s[k]:
                raise ValueError(f"{s['sample_id']}: {k} mismatch")
        if r['reference'] != s['reference_text'] or r['geometry_repaired'] != bool(s.get('geometry_repaired')):
            raise ValueError('Reference/geometry mismatch')
        if any(r[k] != v for k,v in score(r['reference'],r['prediction']).items()):
            raise ValueError(f"Scoring mismatch: {s['sample_id']}")
        ordered.append(r)
    return ordered


def baseline(lang, samples, manifest_hash):
    data = read(ROOT / ('tesseract_'+lang) / 'benchmark_result.json')
    if (data['manifest_sha256'] != manifest_hash or data['language'] != lang or data['oem'] != 1 or data['psm'] != 7
        or data['dataset_id'] != 'SPA_VAL_001' or data['engine'] != 'tesseract' or data['failed_regions'] != 0):
        raise ValueError(f'Invalid baseline: {lang}')
    rows = verify_rows(data['results'], samples)
    if any(data[k] != v for k,v in aggregate(rows).items()):
        raise ValueError(f'Baseline aggregate mismatch: {lang}')
    return data, rows


def report(label, rows, seconds=None, **extra):
    result = dict(label=label, dataset_id='SPA_VAL_001', production_approved=False,
                  training_overlap_verified=False, full_page_validation=False,
                  processing_time_seconds=seconds, **aggregate(rows), **extra)
    result['document_groups'] = {g:aggregate([r for r in rows if r['document_group']==g]) for g in sorted({r['document_group'] for r in rows})}
    result['repaired_subset'] = aggregate([r for r in rows if r['geometry_repaired']])
    result['results'] = rows
    return result


def show(name, m):
    print(f"{name:26} CER={m['normalized_cer']:.2%} | WER={m['normalized_wer']:.2%} | exact={m['exact_matches']}/{m['reference_regions']} | empty={m['empty_predictions']} | failed={m['failed_regions']}", flush=True)


def tess(image, language='spa+spa_old', psm=7):
    env = dict(os.environ, OMP_THREAD_LIMIT='1', OMP_NUM_THREADS='1')
    proc = subprocess.run([str(TESSERACT_EXE), str(image), 'stdout', '--tessdata-dir',str(TESSDATA_DIR), '-l',language,'--oem','1','--psm',str(psm)],
                          capture_output=True, encoding='utf-8', errors='strict', timeout=120, env=env)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or f'Tesseract exit {proc.returncode}')
    return proc.stdout.strip()


def combined_one(base):
    start = perf_counter()
    try:
        text = tess(PROJECT/base['image_file'])
        return row(base,text, processing_time_seconds=perf_counter()-start)
    except Exception as exc:
        return row(base,'','failed',str(exc),processing_time_seconds=perf_counter()-start)


def paddle_results(model, paths, batch_size):
    results = list(model.predict(input=[str(p) for p in paths] if len(paths)>1 else str(paths[0]),batch_size=batch_size))
    if len(results) != len(paths):
        raise ValueError('Paddle result count differs')
    parsed = []
    for path, result in zip(paths,results):
        if len(paths)>1:
            input_path = result.get('input_path')
            if not input_path or Path(input_path).name != path.name:
                raise ValueError('Cannot verify Paddle batch result order')
        text, conf = result['rec_text'], float(result['rec_score'])
        if not isinstance(text,str) or not math.isfinite(conf) or not 0<=conf<=1:
            raise ValueError('Invalid Paddle result')
        parsed.append((text.strip(),conf))
    return parsed


def run_paddle(bases, batch, threads):
    import paddle
    import paddleocr
    from paddleocr import TextRecognition
    start = perf_counter()
    model = TextRecognition(model_name=MODEL_NAME, model_dir=str(MODEL), device='cpu',cpu_threads=threads,enable_mkldnn=False)
    loading = perf_counter()-start
    print(f'Paddle model loaded: {loading:.2f}s',flush=True)
    # Check a small pilot for mapping and prediction parity before enabling batching.
    if batch>1:
        pilot = [PROJECT/b['image_file'] for b in bases[:min(batch,8)]]
        try:
            grouped = paddle_results(model,pilot,batch)
            singles = [paddle_results(model,[p],1)[0] for p in pilot]
            if any(a[0]!=b[0] for a,b in zip(grouped,singles)):
                raise ValueError('Pilot batch text differs from single-image inference')
        except Exception as exc:
            print(f'Batch pilot failed; using single-image mode: {exc}',flush=True)
            batch=1
    print(f'Paddle batch size: {batch}',flush=True)
    rows=[]
    start=perf_counter()
    for offset in range(0,len(bases),batch):
        chunk=bases[offset:offset+batch]
        paths=[PROJECT/b['image_file'] for b in chunk]
        try:
            parsed=paddle_results(model,paths,batch)
            rows.extend(row(b,text,recognition_confidence=conf) for b,(text,conf) in zip(chunk,parsed))
        except Exception as exc:
            print(f'Batch {offset}: retrying individually ({exc})',flush=True)
            for b,p in zip(chunk,paths):
                try:
                    text,conf=paddle_results(model,[p],1)[0]
                    rows.append(row(b,text,recognition_confidence=conf))
                except Exception as single_error:
                    rows.append(row(b,'','failed',str(single_error),recognition_confidence=None))
        if len(rows)%100 < batch or len(rows)==len(bases):
            print(f'Paddle {len(rows)}/{len(bases)}',flush=True)
        if len(rows)>=8 and all(r['status']=='failed' for r in rows):
            raise RuntimeError('All initial Paddle predictions failed; inspect errors')
    return rows,perf_counter()-start,dict(model_loading_seconds=loading,actual_batch_size=batch,paddleocr_version=paddleocr.__version__,paddlepaddle_version=paddle.__version__)


def cached(name, config, samples):
    path=OUT/name/'benchmark_result.json'
    if path.is_file():
        data=read(path)
        if data.get('run_config')==config and data.get('failed_regions')==0:
            rows=verify_rows(data['results'],samples)
            if any(data[k]!=v for k,v in aggregate(rows).items()):
                raise ValueError(f'Cached aggregate mismatch: {name}')
            print(f'Reusing completed {name}',flush=True)
            return data,rows
    return None


def padded_retry(base):
    # Only applied when both primary spa and Paddle outputs are empty.
    from PIL import Image, ImageOps
    with TemporaryDirectory() as temp:
        target=Path(temp)/'retry.png'
        with Image.open(PROJECT/base['image_file']) as im:
            gray=ImageOps.grayscale(im)
            padded=ImageOps.expand(gray,border=10,fill=255)
            padded.save(target)
        for psm in (7,13):
            prediction=tess(target,'spa',psm)
            if prediction.strip():
                return prediction,f'tesseract_spa_gray_pad_psm{psm}'
    return '', 'unresolved'


def fallback_one(pair):
    base,pad=pair
    if base['prediction'].strip():
        return row(base,base['prediction'],selected_engine='tesseract_spa',requires_human_review=True)
    if pad['status']=='success' and pad['prediction'].strip():
        return row(base,pad['prediction'],selected_engine='paddleocr',requires_human_review=True)
    try:
        prediction,source=padded_retry(base)
        return row(base,prediction,selected_engine=source,requires_human_review=True)
    except Exception as exc:
        return row(base,'','failed',str(exc),selected_engine='unresolved',requires_human_review=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers',type=int,default=6)
    parser.add_argument('--batch-size',type=int,default=8)
    parser.add_argument('--paddle-threads',type=int,default=6)
    args=parser.parse_args()
    if not 1<=args.workers<=12 or not 1<=args.batch_size<=32 or not 1<=args.paddle_threads<=12:
        parser.error('workers/threads 1–12, batch size 1–32')
    start=perf_counter()
    data=read(fondue.MANIFEST); original=read(fondue.ORIGINAL)
    mh=digest(fondue.MANIFEST)
    if digest(fondue.ORIGINAL)!=data['original_manifest_sha256']:
        raise ValueError('Original manifest checksum mismatch')
    samples=fondue.validate_manifest(data,original)
    for s in samples:
        img,ref=PROJECT/s['image_file'],PROJECT/s['reference_file']
        if digest(img)!=s['image_sha256'] or digest(ref)!=s['reference_sha256'] or ref.read_text(encoding='utf-8-sig').strip()!=s['reference_text']:
            raise ValueError(f"Input mismatch: {s['sample_id']}")
    a,spa=baseline('spa',samples,mh); b,old=baseline('spa_old',samples,mh)
    model_hashes={f'{lang}.traineddata':digest(TESSDATA_DIR/f'{lang}.traineddata') for lang in ('spa','spa_old')}
    for base in (a,b):
        if any(model_hashes[k]!=v for k,v in base['model_sha256'].items()):
            raise ValueError('Tesseract model hash differs from saved baseline')
    version=subprocess.run([str(TESSERACT_EXE),'--version'],capture_output=True,encoding='utf-8',errors='replace',check=True).stdout.splitlines()[0]
    if any(base['engine_version']!=version for base in (a,b)):
        raise ValueError('Tesseract version differs from saved baseline')
    print('950 verified input pairs; spa and spa_old results reused.',flush=True)
    config=dict(manifest_sha256=mh,language='spa+spa_old',model_hashes=model_hashes,engine_version=version,engine_sha256=digest(TESSERACT_EXE),workers=args.workers,omp_threads=1,oem=1,psm=7,script_sha256=digest(Path(__file__)))
    hit=cached('combined',config,samples)
    if hit: comb,combined=hit
    else:
        t=perf_counter(); combined=[]
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for i,r in enumerate(pool.map(combined_one,spa),1):
                combined.append(r)
                if i%100==0 or i==len(spa): print(f'Combined Tesseract {i}/{len(spa)}',flush=True)
        comb=report('tesseract_spa_plus_spa_old',combined,perf_counter()-t,run_config=config)
        write(OUT/'combined/benchmark_result.json',comb)
    import paddle, paddleocr
    pconfig=dict(manifest_sha256=mh,model_name=MODEL_NAME,model_hashes={n:digest(MODEL/n) for n in ('inference.json','inference.pdiparams','inference.yml')},batch_size=args.batch_size,cpu_threads=args.paddle_threads,enable_mkldnn=False,paddleocr_version=paddleocr.__version__,paddlepaddle_version=paddle.__version__,script_sha256=digest(Path(__file__)))
    hit=cached('paddle',pconfig,samples)
    if hit: pd,pad=hit
    else:
        pad,elapsed,info=run_paddle(spa,args.batch_size,args.paddle_threads)
        pd=report('paddleocr',pad,elapsed,run_config=pconfig,**info)
        write(OUT/'paddle/benchmark_result.json',pd)
    if comb['failed_regions'] or pd['failed_regions']:
        raise RuntimeError('Recognition failures recorded; inspect individual results and rerun. Completed successful phases are reusable.')
    t=perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        fallback=list(pool.map(fallback_one,zip(spa,pad)))
    fb=report('spa_empty_fallback',fallback,perf_counter()-t,selection_uses_ground_truth=False,additional_processing_only=True,
              route_counts=dict(Counter(r['selected_engine'] for r in fallback)),all_predictions_require_human_review=True)
    write(OUT/'fallback/benchmark_result.json',fb)
    models={'spa':spa,'spa_old':old,'spa_plus_spa_old':combined,'paddleocr':pad}
    oracle=[]; wins=Counter(); agreements=0; review=[]
    for items in zip(*models.values()):
        candidates=dict(zip(models,items))
        lowest=min(r['normalized_character_errors'] for r in items)
        best=[name for name,r in candidates.items() if r['normalized_character_errors']==lowest]
        wins[best[0] if len(best)==1 else 'tie']+=1
        oracle.append(candidates[best[0]])
        # Raw exact agreement deliberately conservative; no GT involved.
        agrees=bool(items[0]['prediction'].strip()) and len({r['prediction'].strip() for r in items})==1
        agreements+=int(agrees)
        if not agrees:
            review.append(dict(sample_id=items[0]['sample_id'],image_file=items[0]['image_file'],bbox=items[0]['bbox'],predictions={k:r['prediction'] for k,r in candidates.items()},requires_human_review=True))
    metrics={k:aggregate(v) for k,v in models.items()}
    metrics.update(empty_fallback=aggregate(fallback),oracle=aggregate(oracle))
    summary=dict(dataset_id='SPA_VAL_001',manifest_sha256=mh,reference_regions=len(spa),models=metrics,
                 timings_seconds={'spa':a['processing_time_seconds'],'spa_old':b['processing_time_seconds'],'combined':comb['processing_time_seconds'],'paddle':pd['processing_time_seconds'],'fallback_additional':fb['processing_time_seconds']},
                 fallback_route_counts=fb['route_counts'],fallback_nonempty_recovered=sum(not x['prediction'].strip() and bool(y['prediction'].strip()) for x,y in zip(spa,fallback)),
                 oracle_winners=dict(wins),oracle_deployable=False,all_model_raw_agreements=agreements,disagreement_count=len(review),confidence_calibrated=False,training_overlap_verified=False,language_verified=False,alignment_verified=False,full_page_validation=False,production_approved=False,
                 total_this_run_seconds=perf_counter()-start)
    write(OUT/'comparison.json',summary); write(OUT/'disagreement_review.json',review)
    print('\nSPANISH ACCELERATED BENCHMARK COMPLETED',flush=True)
    for name,m in metrics.items(): show(name,m)
    print('Fallback routes:',fb['route_counts']); print('Recovered empty spa predictions:',summary['fallback_nonempty_recovered'])
    print('All-model raw agreements:',agreements,'| disagreements:',len(review))
    print('Timings:',summary['timings_seconds']); print('Production approved: False')
    print('Output:',OUT)


if __name__=='__main__':
    main()
