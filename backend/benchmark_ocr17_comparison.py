"""Compare saved OCR17 results; no OCR inference or third-party dependencies."""
import argparse
import json
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / 'datasets' / 'historical_benchmark' / 'independent_validation' / 'results' / 'FRA_VAL_002'
DEN = ('strict_reference_characters', 'normalized_reference_characters', 'reference_words', 'convention_reference_characters')
NUM = ('strict_character_errors', 'normalized_character_errors', 'word_errors', 'convention_character_errors')
METRICS = ('strict_cer', 'normalized_cer', 'normalized_wer', 'convention_normalized_cer')
EXACT = ('strict_exact_match', 'exact_match', 'convention_exact_match')

def aggregate(rows):
    result = {k: sum(r[k] for r in rows) for k in DEN + NUM}
    result.update({k: result[n]/result[d] if result[d] else None for k,n,d in zip(METRICS,NUM,DEN)})
    result.update({k+'es': sum(r[k] for r in rows) for k in EXACT})
    result['samples'] = len(rows)
    return result

def agreement_key(s):
    # Conservative review key: preserve case, accents, digits and punctuation.
    return ' '.join(unicodedata.normalize('NFC',s).split())

def load(path, engine):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if data['dataset_id'] != 'FRA_VAL_002' or data['engine'] != engine:
        raise ValueError(f'Wrong dataset/engine: {path}')
    rows = {r['sample_id']:r for r in data['results']}
    if len(rows) != 360 or len(data['results']) != 360:
        raise ValueError('Expected 360 unique results')
    for key,value in aggregate(list(rows.values())).items():
        if key in data and data[key] != value:
            raise ValueError(f'Inconsistent saved score: {engine} {key}')
    if any(r['status'] != 'success' or not r['prediction'].strip() for r in rows.values()):
        raise ValueError('Failed or empty predictions found; inspect before comparison')
    return data,rows

def compare(t_path,p_path,out):
    td,t = load(t_path,'tesseract'); pd,p = load(p_path,'paddleocr')
    if t.keys()!=p.keys() or td['source_commit']!=pd['source_commit'] or td['convention_normalization']!=pd['convention_normalization']:
        raise ValueError('Benchmark provenance mismatch')
    pairs=[]; oracle=[]; consensus=[]; review=[]; winners=Counter()
    for sid in sorted(t):
        a,b=t[sid],p[sid]
        for k in ('reference','image_file','image_sha256','reference_sha256','short_reference')+DEN:
            if a[k]!=b[k]: raise ValueError(f'Mismatch {sid}: {k}')
        ae,be=a['normalized_character_errors'],b['normalized_character_errors']
        winner='tesseract' if ae<be else 'paddleocr' if be<ae else 'tie'
        winners[winner]+=1
        chosen=a if ae<be else b # deterministic tie: PaddleOCR
        oracle.append(chosen)
        agrees=agreement_key(a['prediction'])==agreement_key(b['prediction'])
        row={'sample_id':sid,'reference':a['reference'],'image_file':a['image_file'],
             'tesseract_prediction':a['prediction'],'paddle_prediction':b['prediction'],
             'paddle_confidence':b['recognition_confidence'],'tesseract_character_errors':ae,
             'paddle_character_errors':be,'oracle_winner':winner,'oracle_prediction':chosen['prediction'],
             'agreement':agrees,'requires_disagreement_review':not agrees,
             'paddle_exact_match':b['exact_match'],'paddle_strict_exact_match':b['strict_exact_match']}
        pairs.append(row)
        if agrees: consensus.append(b)
        else: review.append(row)
    all_p=list(p.values()); all_t=list(t.values())
    # Thresholds are diagnostic, not calibrated or selected for deployment.
    thresholds=[]
    for cutoff in (.95,.98,.99):
        subset=[r for r in all_p if r['recognition_confidence'] is not None and r['recognition_confidence']>=cutoff]
        thresholds.append({'threshold':cutoff,'coverage':len(subset)/360,
                           'nonexact_samples':sum(not r['exact_match'] for r in subset),**aggregate(subset)})
    result={'dataset_id':'FRA_VAL_002','source_commit':td['source_commit'],
            'same_reference_inputs':True,'uses_saved_scores':True,'training_overlap_verified':False,
            'production_approved':False,'confidence_calibrated':False,
            'oracle_deployable':False,'oracle_rule':'Minimum normalized character errors using reference; ties favor PaddleOCR. Other metrics are for the same chosen predictions.',
            'agreement_rule':'NFC and collapsed whitespace; preserve punctuation, case, accents and digits.',
            'winners':{k:winners[k] for k in ('tesseract','paddleocr','tie')},
            'tesseract':aggregate(all_t),'paddleocr':aggregate(all_p),'oracle':aggregate(oracle),
            'consensus_subset':aggregate(consensus),'agreement_count':len(consensus),
            'disagreement_count':len(review),'agreement_coverage':len(consensus)/360,
            'paddle_confidence_threshold_diagnostics':thresholds,'results':pairs}
    out.mkdir(parents=True,exist_ok=True)
    (out/'comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'disagreement_review.json').write_text(json.dumps(review,ensure_ascii=False,indent=2),encoding='utf-8')
    print('OCR17 MULTI-MODEL COMPARISON COMPLETED')
    print('Identical reference inputs: True | Samples: 360')
    for label in ('tesseract','paddleocr','oracle','consensus_subset'):
        m=result[label]; cer=m['normalized_cer']; wer=m['normalized_wer']
        print(f"{label}: samples={m['samples']} | CER={cer:.2%} | WER={wer:.2%} | exact={m['exact_matches']}" if cer is not None else f'{label}: no samples')
    print('Winners:',result['winners'])
    print('Agreement:',len(consensus),'Disagreement:',len(review))
    for m in thresholds:
        print(f"Paddle confidence >= {m['threshold']:.0%}: coverage={m['coverage']:.2%}, nonexact={m['nonexact_samples']}/{m['samples']}")
    print('Oracle deployable: False | Confidence calibrated: False | Production approved: False')
    print('Output:',out)
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tesseract',type=Path,default=ROOT/'tesseract_printed'/'benchmark_result.json')
    parser.add_argument('--paddle',type=Path,default=ROOT/'paddle_printed'/'benchmark_result.json')
    parser.add_argument('--output',type=Path,default=ROOT/'comparison')
    args=parser.parse_args()
    compare(args.tesseract,args.paddle,args.output)
