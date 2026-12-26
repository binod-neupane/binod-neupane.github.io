#!/usr/bin/env python3
"""Cache official programme tables and archive text for the syllabus renderer."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import subprocess

import fitz
from lxml import html

from import_programme_syllabuses import NEW_SOURCE, SITE, path_from_archive


def fetch(url, target):
    if not target.exists():
        subprocess.run(['curl', '-fLsS', '--retry', '2', '--max-time', '30', url, '-o', str(target)], check=True)


def official_pages(catalogue, cache):
    directory = cache / 'official'
    directory.mkdir(exist_ok=True)
    index = directory / 'index.html'
    fetch(NEW_SOURCE, index)
    root = html.parse(str(index))
    known = {p['slug'] for p in catalogue['programmes']}
    urls = {}
    for a in root.xpath('//a[contains(@href, "curriculum-structure")]'):
        slug = re.sub(r'[^a-z0-9]+', '-', a.text_content().strip().lower()).strip('-')
        if slug in known:
            urls[slug] = a.get('href').replace('http://', 'https://')
    if set(urls) != known:
        raise ValueError(f'Missing official programme pages: {sorted(known - set(urls))}')
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda item: fetch(item[1], directory / f'{item[0]}.html'), urls.items()))
    (directory / 'links.json').write_text(json.dumps(urls, indent=2) + '\n')


def render_ocr(page, clip):
    pixels = page.get_pixmap(clip=clip, matrix=fitz.Matrix(1.95, 1.95), colorspace=fitz.csGRAY)
    result = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '6', 'tsv'], input=pixels.tobytes('png'),
                            capture_output=True, timeout=45, check=True, env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
    rows = csv.DictReader(io.StringIO(result.stdout.decode(errors='replace')), delimiter='\t')
    lines = {}
    confident = total = 0
    for row in rows:
        word = row.get('text')
        if row['level']=='5' and word:
            lines.setdefault(tuple(row[k] for k in ('block_num','par_num','line_num')), []).append(word)
            total += len(word)
            if float(row['conf']) >= 60:
                confident += len(word)
    return '\n'.join(' '.join(words) for words in lines.values()), round(confident/max(1,total),2)


def prepared_pages(source, output):
    with fitz.open(source) as doc:
        result = []
        for page in doc:
            rect = page.rect
            halves = [fitz.Rect(0,0,rect.width/2,rect.height), fitz.Rect(rect.width/2,0,rect.width,rect.height)]
            for clip in halves if rect.width > rect.height*1.23 else [rect]:
                text = '\n\n'.join(x[4].strip() for x in page.get_text('blocks', clip=clip, sort=True) if x[6]==0)
                native = sum(c.isalpha() for c in text) >= 55
                confidence = 1
                if not native:
                    text, confidence = render_ocr(page, clip)
                result.append(dict(text=text,page=page.number+1,confidence=confidence,native=native))
    output.write_text(json.dumps(result, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-repo', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    args = parser.parse_args()
    cache, archive = args.cache, args.source_repo
    catalogue = json.loads((SITE/'catalog.json').read_text())
    revision = subprocess.check_output(['git', '-C', str(archive), 'rev-parse', 'HEAD'], text=True).strip()
    if revision != catalogue['archiveRevision']:
        raise ValueError('The archive checkout must match the syllabus catalogue revision.')
    for folder in ('text', 'ocr'):
        (cache/folder).mkdir(parents=True, exist_ok=True)
    official_pages(catalogue,cache)
    paths = {path_from_archive(s['pdf']) for p in catalogue['programmes'] for terms in p['curricula'].values()
             for t in terms for s in t['subjects'] if s.get('detail')!='Course outline only'}

    def native(path):
        key = sha256(path.encode()).hexdigest()[:24]
        dest = cache/'text'/(key+'.txt')
        if not dest.exists():
            subprocess.run(['pdftotext','-layout', str(archive/path), str(dest)],check=True)
        raw = dest.read_text(errors='replace')
        scan = any(sum(c.isalnum() for c in page)<55 for page in raw.split('\f')[:-1])
        return path, {'file':dest.name,'ocr':scan,'chars':len(raw.strip())}

    with ThreadPoolExecutor(8) as pool:
        records = dict(pool.map(native,sorted(paths)))
    (cache/'files.json').write_text(json.dumps(records, indent=2) + '\n')

    def scan(item):
        path, row = item
        source = archive/path
        dest = cache/'ocr'/Path(row['file']).with_suffix('.json')
        if dest.exists():
            return
        needed = row['ocr']
        if not needed and '/old/' in path:
            with fitz.open(source) as pdf:
                needed = any(p.rect.width>p.rect.height*1.23 for p in pdf)
        if needed:
            prepared_pages(source,dest)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(scan,records.items()))
    print(f'Prepared {len(records)} source PDFs.')

if __name__=='__main__':
    main()
