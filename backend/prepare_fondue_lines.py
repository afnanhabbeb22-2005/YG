"""Prepare FoNDUE ALTO text-line crops; no OCR inference or source edits."""
import hashlib
import json
import math
import random
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

PROJECT = Path(__file__).resolve().parent.parent
ROOT = PROJECT / 'datasets/historical_benchmark/independent_validation'
SOURCE = ROOT / 'sources/fondue_spanish/test'
OUTPUT = ROOT / 'regions/SPA_VAL_001'
META = ROOT / 'metadata/SPA_VAL_001'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local(element):
    return element.tag.rsplit('}', 1)[-1]


def nodes(element, name):
    return [n for n in element.iter() if local(n) == name]


def relative(path):
    return path.relative_to(PROJECT).as_posix()


def line_text(line):
    # Retain explicit spaces and hyphens when present; fall back to
    # word separation only when the exporter omitted SP entirely.
    tokens = [n for n in line if local(n) in ('String', 'SP', 'HYP')]
    explicit = any(local(n) == 'SP' for n in tokens)
    out = []
    previous = None
    for token in tokens:
        kind = local(token)
        if kind == 'SP':
            out.append(' ')
        elif kind == 'HYP':
            out.append(token.get('CONTENT', '-'))
        else:
            if not explicit and previous == 'String':
                out.append(' ')
            out.append(token.get('CONTENT', ''))
        previous = kind
    return ''.join(out).strip()


def parse_polygon(line):
    shapes = [n for n in line if local(n) == 'Shape']
    polygons = [p for s in shapes for p in nodes(s, 'Polygon')]
    if len(polygons) != 1:
        raise ValueError(f'Expected one line polygon, found {len(polygons)}')
    raw = polygons[0].get('POINTS', '')
    nums = [float(x) for x in re.split(r'[,\s]+', raw.strip()) if x]
    if len(nums) < 6 or len(nums) % 2 or not all(map(math.isfinite, nums)):
        raise ValueError('Invalid polygon coordinates')
    points = list(zip(nums[::2], nums[1::2]))
    area = abs(sum(x1*y2-x2*y1 for (x1,y1),(x2,y2) in zip(points, points[1:]+points[:1]))) / 2
    if area <= 0:
        raise ValueError('Degenerate polygon')
    return points


def crop_line(image, points):
    w, h = image.size
    if any(x < 0 or y < 0 or x > w or y > h for x,y in points):
        raise ValueError('Polygon outside page bounds')
    box = (max(0, math.floor(min(x for x,y in points))),
           max(0, math.floor(min(y for x,y in points))),
           min(w, math.ceil(max(x for x,y in points))+1),
           min(h, math.ceil(max(y for x,y in points))+1))
    if box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError('Empty crop')
    crop = image.crop(box).convert('RGB')
    mask = Image.new('L', crop.size, 0)
    ImageDraw.Draw(mask).polygon([(x-box[0],y-box[1]) for x,y in points], fill=255)
    # Mask neighboring lines outside the annotated polygon; keep original
    # pixels inside. No rescaling, deskewing or contrast enhancement.
    return Image.composite(crop, Image.new('RGB', crop.size, 'white'), mask), box


def font(size):
    for path in [Path(r'C:\Windows\Fonts\arial.ttf'), Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]:
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def preview(rows, output):
    selected = []
    for page in sorted({r['page_id'] for r in rows}):
        choices = [r for r in rows if r['page_id'] == page]
        selected.extend(random.Random(42).sample(choices, min(2, len(choices))))
    sheet = Image.new('RGB', (1600, 80+145*((len(selected)+1)//2)), 'white')
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 15), 'FoNDUE: annotated text-line crops (2 per page)', fill='black', font=font(28))
    small, normal = font(16), font(19)
    for i,row in enumerate(selected):
        x, y = 10+(i%2)*800, 80+(i//2)*145
        draw.rectangle((x,y,x+780,y+140), fill='#f0f2f4')
        draw.text((x+8,y+5), f"{row['sample_id']} | {row['language_group']}", fill='black', font=small)
        with Image.open(PROJECT / row['image_file']) as img:
            img = ImageOps.contain(img.convert('RGB'), (760,75))
            sheet.paste(img,(x+8,y+28))
        text = 'GT: '+row['reference_text']
        while len(text)>4 and draw.textlength(text,font=normal)>760:
            text=text[:-4]+'...'
        draw.text((x+8,y+108), text, fill='black', font=normal)
    sheet.save(output)
    return [r['sample_id'] for r in selected]


def main():
    META.mkdir(parents=True,exist_ok=True)
    OUTPUT.mkdir(parents=True,exist_ok=True)
    source = json.loads((SOURCE/'source_manifest.json').read_text(encoding='utf-8-sig'))
    inspection = json.loads((META/'xml_inspection.json').read_text(encoding='utf-8-sig'))
    assert len(source['files']) == 36 and len(inspection['pages']) == 18
    assert set(source['test_page_ids']) == {p['page_id'] for p in inspection['pages']}
    for item in source['files']:
        path = SOURCE/item['filename']
        if digest(path) != item['sha256'].lower():
            raise RuntimeError(f'Source checksum mismatch: {path}')
    print('All 36 source checksums verified.')
    rows, failures = [], []
    seen = set()
    for page in inspection['pages']:
        page_id = page['page_id']
        group = 'spanish_candidate' if page_id.startswith('Moreno_') else 'catalan_or_mixed'
        xml_path, image_path = SOURCE/page['xml_file'], SOURCE/page['image_file']
        root = ET.parse(xml_path).getroot()
        if local(root).lower() != 'alto':
            raise RuntimeError(f'Unexpected annotation format: {xml_path}')
        units = nodes(root, 'MeasurementUnit')
        if units and (units[0].text or '').strip().lower() != 'pixel':
            raise RuntimeError(f'Non-pixel measurement units in {xml_path}')
        lines = nodes(root,'TextLine')
        if len(lines) != page['text_lines']:
            raise RuntimeError(f'Line count changed: {page_id}')
        with Image.open(image_path) as im:
            if im.size != (page['image_width'],page['image_height']):
                raise RuntimeError(f'Page size changed: {page_id}')
            image=im.convert('RGB')
        count=0
        folder=OUTPUT/group/page_id
        folder.mkdir(parents=True,exist_ok=True)
        for index,line in enumerate(lines,1):
            line_id=line.get('ID') or line.get('id')
            sid=f'{page_id}_{index:03d}'
            try:
                if not line_id or (page_id,line_id) in seen:
                    raise ValueError('Missing or duplicate annotation ID')
                seen.add((page_id,line_id))
                text=line_text(line)
                if not text:
                    raise ValueError('Empty reference text')
                points=parse_polygon(line)
                crop,box=crop_line(image,points)
                target=folder/f'{sid}.png'
                gt=folder/f'{sid}.gt.txt'
                crop.save(target)
                gt.write_text(text+'\n',encoding='utf-8')
                rows.append(dict(sample_id=sid,page_id=page_id,annotation_id=line_id,
                    xml_line_index=index,language_group=group,language_verified=False,
                    image_file=relative(target),reference_file=relative(gt),reference_text=text,
                    source_image=relative(image_path),source_xml=relative(xml_path),
                    polygon=points,baseline_raw=line.get('BASELINE'),bbox=list(box),
                    annotation_bbox={k:line.get(k) for k in ('HPOS','VPOS','WIDTH','HEIGHT')},
                    crop_size=list(crop.size),image_sha256=digest(target),reference_sha256=digest(gt),
                    alignment_verified=False,transcription_verified=False))
                count+=1
            except Exception as exc:
                failures.append(dict(sample_id=sid,annotation_id=line_id,error=str(exc)))
        print(f'{page_id}: {count}/{len(lines)} | {group}')
    if not rows:
        raise RuntimeError('No lines extracted')
    counts=dict(Counter(r['language_group'] for r in rows))
    contact= META/'reference_contact_sheet.png'
    selected=preview(rows, contact)
    report=dict(dataset_id='SPA_VAL_001',source_tree_sha=source['source_tree_sha'],
        expected_lines=1159,extracted_lines=len(rows),failed_lines=len(failures),
        language_group_counts=counts,reference_characters=sum(len(r['reference_text']) for r in rows),
        reference_words=sum(len(r['reference_text'].split()) for r in rows),
        source_images_modified=False,crop_policy='polygon masked, white exterior; original scale',
        language_verified=False,alignment_verified=False,training_overlap_verified=False,
        production_approved=False,contact_sheet_sample_ids=selected,failures=failures,samples=rows)
    manifest=META/'line_manifest.json'
    manifest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('\nFONDUE LINE EXTRACTION COMPLETED')
    print('Expected lines:',report['expected_lines'])
    print('Extracted lines:',len(rows))
    print('Failed lines:',len(failures))
    print('Language groups:',counts)
    print('Reference characters:',report['reference_characters'])
    print('Reference words:',report['reference_words'])
    print('Contact sheet samples:',len(selected))
    print('Manifest:',manifest)
    print('Contact sheet:',contact)
    if failures:
        print('WARNING: Inspect failures before benchmarking.')

if __name__=='__main__':
    main()
