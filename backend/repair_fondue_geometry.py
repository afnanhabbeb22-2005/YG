"""Repair 11 confirmed FoNDUE polygons; retain original inputs and manifest."""
import copy
import hashlib
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps

PROJECT = Path(__file__).resolve().parent.parent
ROOT = PROJECT / 'datasets/historical_benchmark/independent_validation'
META = ROOT / 'metadata/SPA_VAL_001'
SOURCE = ROOT / 'sources/fondue_spanish/test'
OUTPUT = ROOT / 'regions/SPA_VAL_001/geometry_repaired/Moreno_026_7'
PAGE = 'Moreno_026_7'
TARGETS = {f'{PAGE}_{i:03d}' for i in range(32,43)}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def points(raw):
    vals = [float(v) for v in raw.replace(',', ' ').split()]
    if len(vals) != 4 or not all(map(math.isfinite, vals)):
        raise ValueError('Expected two finite baseline endpoints')
    return list(zip(vals[::2], vals[1::2]))


def repaired_polygon(raw):
    (x,y),(X,Y) = points(raw)
    if X <= x:
        raise ValueError('Unexpected baseline direction')
    # Page-specific offsets selected by visual inspection, in source pixels.
    a,b = x-20, X+12
    slope = (Y-y)/(X-x)
    ya,yb = y+slope*(a-x), y+slope*(b-x)
    return [(a,ya-44),(b,yb-44),(b,yb+10),(a,ya+10)]


def masked_crop(im, poly):
    if any(not (0 <= x < im.width and 0 <= y < im.height) for x,y in poly):
        raise ValueError('Corrected polygon outside source page')
    box = (math.floor(min(x for x,y in poly)),math.floor(min(y for x,y in poly)),
           math.ceil(max(x for x,y in poly))+1,math.ceil(max(y for x,y in poly))+1)
    crop = im.crop(box).convert('RGB')
    mask = Image.new('L',crop.size,0)
    ImageDraw.Draw(mask).polygon([(x-box[0],y-box[1]) for x,y in poly],fill=255)
    return Image.composite(crop,Image.new('RGB',crop.size,'white'),mask),list(box)


def checked(path, expected):
    if digest(path) != expected.lower():
        raise RuntimeError(f'Checksum mismatch: {path}')


def relative(path):
    return path.relative_to(PROJECT).as_posix()


def main():
    original_path = META/'line_manifest.json'
    original = read_json(original_path)
    source = read_json(SOURCE/'source_manifest.json')
    assert original['dataset_id']=='SPA_VAL_001' and len(original['samples'])==1159
    assert original['failed_lines']==0 and original['source_tree_sha']==source['source_tree_sha']
    assert len(source['files'])==36
    for item in source['files']:
        checked(SOURCE/item['filename'],item['sha256'])
    print('All 36 original source checksums verified.')
    rows = original['samples']
    assert len({r['sample_id'] for r in rows})==1159
    for row in rows:
        checked(PROJECT/row['image_file'],row['image_sha256'])
        checked(PROJECT/row['reference_file'],row['reference_sha256'])
        if (PROJECT/row['reference_file']).read_text(encoding='utf-8-sig').strip()!=row['reference_text']:
            raise RuntimeError(f"Reference mismatch: {row['sample_id']}")
    print('All 1159 existing crop and reference checksums verified.')
    selected = sorted((r for r in rows if r['sample_id'] in TARGETS),key=lambda r:r['sample_id'])
    assert len(selected)==11 and all(r['page_id']==PAGE for r in selected)
    xml = ET.parse(SOURCE/f'{PAGE}.xml').getroot()
    ns={'a':xml.tag.split('}')[0][1:]}
    lines=xml.findall('.//a:TextLine',ns)
    page=xml.find('.//a:Page',ns)
    with Image.open(SOURCE/f'{PAGE}.jpg') as source_image:
        im=source_image.convert('RGB')
    assert im.size==(int(page.get('WIDTH')),int(page.get('HEIGHT')))==(1737,2508)
    OUTPUT.mkdir(parents=True,exist_ok=True)
    updated = copy.deepcopy(original)
    lookup={r['sample_id']:r for r in updated['samples']}
    preview=Image.new('RGB',(1450,90+150*len(selected)),'white')
    draw=ImageDraw.Draw(preview)
    from prepare_fondue_lines import font
    draw.text((15,12),'FoNDUE: 11 repaired line crops | original vs baseline-guided',fill='black',font=font(26))
    draw.text((15,53),'Original polygon crop',fill='black',font=font(20))
    draw.text((410,53),'Corrected crop (original JPG pixels)',fill='black',font=font(20))
    records=[]
    for j,row in enumerate(selected):
        sid=row['sample_id']; line=lines[row['xml_line_index']-1]
        assert line.get('ID')==row['annotation_id'] and line.get('BASELINE')==row['baseline_raw']
        assert line.find('a:String',ns).get('CONTENT').strip()==row['reference_text']
        poly=repaired_polygon(row['baseline_raw'])
        crop,box=masked_crop(im,poly)
        dest=OUTPUT/f'{sid}.png'; crop.save(dest)
        new=lookup[sid]
        old={k:copy.deepcopy(row[k]) for k in ('image_file','image_sha256','bbox','polygon','crop_size')}
        new.update(image_file=relative(dest),image_sha256=digest(dest),bbox=box,
                   polygon=poly,crop_size=list(crop.size),original_crop=old,
                   geometry_repaired=True,geometry_method='page-specific baseline band v1',
                   alignment_verified=False)
        assert new['reference_sha256']==row['reference_sha256']
        records.append({'sample_id':sid,'annotation_id':row['annotation_id'],
                        'old_width':row['crop_size'][0],'new_width':crop.width,
                        'old_bbox':row['bbox'],'new_bbox':box})
        y=90+j*150
        draw.rectangle((5,y,1445,y+145),fill='#f0f2f4')
        draw.text((15,y+4),sid,fill='black',font=font(18))
        with Image.open(PROJECT/row['image_file']) as before:
            old_img=ImageOps.contain(before.convert('RGB'),(370,88))
        preview.paste(old_img,(15,y+30))
        preview.paste(ImageOps.contain(crop,(1010,88)),(410,y+30))
        draw.text((410,y+120),'GT: '+row['reference_text'],fill='black',font=font(18))
        print(f"{sid}: {row['crop_size'][0]} -> {crop.width} px")
    updated['crop_policy']='original polygons except 11 page-specific baseline-guided repairs'
    updated['geometry_repair_count']=len(records)
    updated['geometry_repair_records']=records
    updated['original_manifest_sha256']=digest(original_path)
    updated['alignment_verified']=False
    updated['production_approved']=False
    updated['geometry_repair_review_pending']=True
    assert all(a['reference_text']==b['reference_text'] and a['reference_sha256']==b['reference_sha256'] for a,b in zip(rows,updated['samples']))
    assert all(a==b for a,b in zip(rows,updated['samples']) if a['sample_id'] not in TARGETS)
    dest_manifest=META/'line_manifest_repaired.json'
    dest_manifest.write_text(json.dumps(updated,ensure_ascii=False,indent=2),encoding='utf-8')
    sheet=META/'geometry_repair_comparison.png'; preview.save(sheet)
    print('\nFONDUE GEOMETRY REPAIR COMPLETED')
    print('Repaired crops:',len(records))
    print('Unchanged crops:',len(rows)-len(records))
    print('Total lines:',len(rows))
    print('Spanish candidate lines:',updated['language_group_counts']['spanish_candidate'])
    print('Reference transcriptions modified: False')
    print('Original source files modified: False')
    print('Original manifest modified: False')
    print('Manifest:',dest_manifest)
    print('Comparison:',sheet)

if __name__=='__main__':
    main()
