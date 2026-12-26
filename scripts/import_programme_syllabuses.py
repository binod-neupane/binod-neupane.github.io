#!/usr/bin/env python3
"""Compile archive transcriptions and official revision tables into programme JSON."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import re
from pathlib import Path
import subprocess
from urllib.parse import quote, unquote, urlsplit

from lxml import html

from import_civil_syllabuses import FIELDS, clean, download_pdf
from old_syllabus_schemes import infer_schemes

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / 'ioe-syllabus'
OLD_SOURCE = 'https://ioe.tu.edu.np/pages/bachelor-2009-curriculum-3146'
NEW_SOURCE = 'https://ioe.tu.edu.np/pages/bachelor-2594'
RUNNING_HEADER = re.compile(r'^\s*(?:\d+\s*\|\s*)?curriculum\s*[—–-]', re.I)
HEADER_CODE = re.compile(r'^\s*\(?([A-Z]{2,5})[\s.-]*(\d{3,5})\)?\s*$', re.I)
MARKER = re.compile(r'[\ue000-\uf8ff]')
SYMBOLS = str.maketrans({'\uf067': 'γ', '\uf0b0': '°', '\uf076': '•', '\uf070': 'π',
                        '\uf0b7': '•', '\uf044': 'Δ', '\uf02d': '−', '\uf0d6': '✓'})


def code_key(code):
    return re.sub(r'[^A-Z0-9-]', '', code.upper())


def name_key(name):
    return re.sub(r'[^a-z0-9]', '', name.lower())


def path_from_archive(url):
    return unquote(urlsplit(url).path).split('/', 4)[4]


def curriculum_tables(document):
    semesters = []
    for table in document.xpath('//table'):
        subjects = []
        for row in table.xpath('.//tr'):
            cells = row.xpath('./td')
            if len(cells) != 16 or not clean(cells[0].text_content()).isdigit():
                continue
            name = clean(cells[2].text_content()).rstrip('*').strip()
            code = clean(cells[1].text_content())
            if not name or not code:
                continue
            subject = {'name': name, 'code': code,
                       'scheme': {key: clean(cells[column].text_content()) for key, column in FIELDS}}
            if urls := cells[2].xpath('.//a/@href'):
                subject['officialPdf'] = urls[0].replace('http://', 'https://')
            if supplements := cells[15].xpath('.//a/@href'):
                subject['officialSupplementPdf'] = supplements[0].replace('http://', 'https://')
            subjects.append(subject)
        if subjects:
            semesters.append({'semester': len(semesters) + 1, 'subjects': subjects})
    return semesters


def chapter_starts(text):
    lines = text.splitlines()
    starts = []
    for i, line in enumerate(lines):
        match = HEADER_CODE.fullmatch(line)
        if not match or i == 0:
            continue
        lead = [j for j in range(max(0, i - 6), i) if lines[j].strip()]
        near = ' '.join(lines[i + 1:i + 11])
        if not lead or not re.search(r'(?i)\b(?:lecture|tutorial|practical|course objective|credit|year\s*:|course description)', near):
            continue
        first = lead[-1]
        if len(lead) > 1 and lines[lead[-2]].strip().isupper() and lines[lead[-1]].strip().isupper() and not RUNNING_HEADER.match(lines[lead[-2]]):
            first = lead[-2]
        starts.append((first, code_key(''.join(match.groups()))))
    return lines, starts


def clean_text(text):
    lines = [line.rstrip() for line in text.translate(SYMBOLS).splitlines() if not RUNNING_HEADER.match(line)]
    return re.sub(r'\n[ \t]*\n[ \t]*\n+', '\n\n', '\n'.join(lines)).strip()


def target_text(text, subject):
    lines, starts = chapter_starts(text)
    expected = code_key(subject['code'])
    if starts:
        chosen = next((index for index, (_, code) in enumerate(starts) if code == expected), None)
        if chosen is not None:
            first = starts[chosen][0]
            end = next((point for point, code in starts[chosen + 1:] if code != expected), len(lines))
            return clean_text('\n'.join(lines[first:end]))
        return ''
    near = ' '.join(lines[:22])
    title = name_key(subject['name'])
    source = name_key(near)
    source_code = code_key(near)
    if expected and expected in source_code or len(title)>8 and title in source:
        return clean_text(text)
    return ''


def options(text, subject):
    limits = re.fullmatch(r'([A-Z]{2,5})(\d{3})-(?:[A-Z]{2,5})?(\d{3})', code_key(subject['code']))
    if not limits:
        return []
    _, first, last = limits.groups()
    starts = []
    pages = text.split('\f')
    for offset, page in enumerate(pages):
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        for i, line in enumerate(lines[1:6], 1):
            match = HEADER_CODE.fullmatch(line)
            if not match or not match[1].upper().startswith('EN') or not int(first) <= int(match[2]) <= int(last):
                continue
            title = ' '.join(lines[:i])
            if title.isupper():
                title = title.title()
            starts.append((offset, title, f'{match[1].upper()} {match[2]}'))
            break
    if not starts or starts[0][0] != 0 or len({s[2] for s in starts}) != len(starts):
        return []
    ends = [p for p, _, _ in starts[1:]] + [len(pages)]
    return [{'name': title, 'code': code, 'pdf': f'{subject["pdf"]}#page={i+1}',
             'text': clean_text('\n\n'.join(pages[i:end])), 'coverage': 'text'}
            for (i, title, code), end in zip(starts, ends)]


def source_text(subject, cache, files):
    pdf = subject.get('pdf')
    if not pdf:
        return 'unlinked', ''
    if subject.get('detail') == 'Course outline only':
        return 'outline-only', ''
    if 'raw.githubusercontent.com/binod-neupane/ioe-resources/' in pdf:
        info = files[path_from_archive(pdf)]
        derived = cache / 'ocr' / info['file'].replace('.txt', '.json')
        text = (cache / 'text' / info['file']).read_text(errors='replace')
        if derived.exists():
            pages = json.loads(derived.read_text())
            if info['ocr'] and any(not p['native'] and p['confidence'] < .74 and len(p['text']) > 80 for p in pages):
                return 'scan-review', ''
            if not info['ocr'] or any(not p['native'] and len(p['text']) > 50 for p in pages):
                text = '\f'.join(p['text'] for p in pages)
                mode = 'ocr-text' if any(not p['native'] and len(p['text']) > 50 for p in pages) else 'text'
            else:
                mode = 'text'
        else:
            if info['ocr']:
                return 'scan-review', ''
            mode = 'text'
    else:
        try:
            pages, _ = download_pdf(pdf, cache/'extra')
        except (OSError, ValueError, subprocess.CalledProcessError):
            return 'pdf-review', ''
        text = '\f'.join(pages)
        mode = 'text'
    if not text or MARKER.search(text.translate(SYMBOLS)) or '\ufffd' in text:
        return 'scan-review' if mode == 'ocr-text' else 'pdf-review', ''
    return mode, text


def enrich(subject, cache, files):
    status, raw = source_text(subject, cache, files)
    variants = options(raw, subject) if raw and '-' in subject['code'] else []
    text = target_text(raw, subject) if raw and not variants else ''
    official = subject.get('officialPdf')
    if not variants and len(text) < 150 and official and official != subject.get('pdf'):
        try:
            pages, _ = download_pdf(official, cache/'extra')
        except (OSError, ValueError, subprocess.CalledProcessError):
            pages = []
        if pages:
            official_raw = '\f'.join(pages)
            new_text = target_text(official_raw, subject)
            new_options = options(official_raw, dict(subject, pdf=official)) if '-' in subject['code'] else []
            if len(new_text) >= 150 or new_options:
                text, variants, status = new_text, new_options, 'text'
                subject['pdf'] = official
    if variants:
        subject['options'] = variants
    elif len(text) >= 150:
        subject['text'] = text
    elif raw:
        if re.search(r'(?i)\bmodel question\b', raw[:450]):
            subject['sourceNote'] = 'The archived link contains a model question rather than the syllabus.'
        else:
            _, headings = chapter_starts(raw)
            first = headings[0][1] if headings else ''
            if first and first != code_key(subject['code']) and '-' not in subject['code']:
                subject['sourceNote'] = f'The source prints a different course code ({first}).'
        status = 'scan-review' if status == 'ocr-text' else 'pdf-review'
    if not raw and status == 'pdf-review' and official == subject.get('pdf'):
        subject['sourceNote'] = 'The linked PDF was unavailable when the source was checked.'
    subject['coverage'] = status
    return subject


def source_rows(program, kind, cache, urls, archive, revision):
    archive_terms = program['curricula'][kind]
    if kind == 'old':
        result = {'source': OLD_SOURCE, 'semesters': archive_terms}
        overview = Path('Syllabus-for-website/Syllabus/old/Engineering')/program['name']/'Program-Overview.pdf'
        if (archive/overview).is_file():
            result['programmeOverview'] = 'https://raw.githubusercontent.com/binod-neupane/ioe-resources/' + revision + '/' + quote(str(overview))
            schemes = infer_schemes(archive/overview)
            for term in archive_terms:
                for row in term['subjects']:
                    if scheme := schemes.get(code_key(row['code'])):
                        row['scheme'] = scheme
        elif program['slug'] == 'aerospace-engineering':
            result['programmeOverview'] = archive_terms[0]['subjects'][0]['pdf']
        return result
    key = program['slug']
    current = curriculum_tables(html.parse(str(cache/'official'/f'{key}.html')))
    if not current:
        raise ValueError(f'No official curriculum rows for {key}')
    matches = defaultdict(list)
    for term in archive_terms:
        for row in term['subjects']:
            matches[code_key(row['code'])].append((term['semester'],row))
    for term in current:
        for row in term['subjects']:
            eligible = matches[code_key(row['code'])]
            src = next((s for number,s in eligible if number==term['semester'] and s['name'].lower()!='micro syllabus'), None)
            if src is None:
                src = next((s for _, s in eligible if name_key(s['name'])==name_key(row['name'])), None)
            if src is not None:
                row['pdf'] = src['pdf']
            elif row.get('officialPdf'):
                row['pdf'] = row['officialPdf']
            for number, extra in eligible:
                if extra['name'].lower()=='micro syllabus':
                    row['supplementPdf'] = extra['pdf']
                    break
    official_codes = {code_key(s['code']) for t in current for s in t['subjects']}
    for term in archive_terms:
        for row in term['subjects']:
            if code_key(row['code']) in official_codes or row['name'].lower()=='micro syllabus':
                continue
            target = next((t for t in current if t['semester'] == term['semester']), None)
            if target is None:
                target = {'semester': term['semester'], 'subjects': []}
                current.append(target)
            target['subjects'].append(dict(row, archiveOnly=True))
    return {'source': urls.get(key, NEW_SOURCE), 'semesters': sorted(current,key=lambda x:x['semester'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', required=True, type=Path, help='Directory containing the original source inventory and extracted text')
    parser.add_argument('--source-repo', type=Path, required=True, help='Local checkout of the IOE archive')
    args = parser.parse_args()
    cache = args.cache
    (cache/'extra').mkdir(exist_ok=True)
    files = json.loads((cache/'files.json').read_text())
    urls = json.loads((cache/'official/links.json').read_text())
    catalogue = json.loads((SITE/'catalog.json').read_text())
    programmes = catalogue['programmes']
    revision = catalogue['archiveRevision']
    audit = []
    def build(pair):
        program, kind = pair
        destination = SITE/program['slug']/kind/'syllabus.json'
        if program['slug']=='civil-engineering' and kind=='new':
            out = json.loads(destination.read_text())
        else:
            out = source_rows(program,kind,cache,urls,args.source_repo,revision)
            for term in out['semesters']:
                for subject in term['subjects']:
                    enrich(subject,cache,files)
                    if link:=subject.get('supplementPdf'):
                        _, text = source_text({'pdf':link},cache,files)
                        if text:
                            subject['supplementText'] = clean_text(text)
            destination.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
        stat=Counter()
        for term in out['semesters']:
            for subject in term['subjects']:
                options_ = subject.get('options', [])
                status = subject.get('coverage', 'text' if subject.get('text') or options_ else 'unlinked')
                stat[status]+=1
                stat['elective-options']+=len(options_)
                audit.append({'programme':program['name'],'edition':kind,'semester':term['semester'],
                              'code':subject['code'],'subject':subject['name'],'coverage':status,
                              'options':len(options_),'marking_scheme':'yes' if subject.get('scheme') else '',
                              'source':subject.get('pdf') or out['source'],
                              'notes':subject.get('sourceNote','')})
        return program['slug'],kind,dict(stat)
    pairs=[(p,kind) for p in programmes for kind in ('old','new')]
    with ThreadPoolExecutor(5) as pool:
        for item in pool.map(build,pairs):
            print(*item,flush=True)
    audit.sort(key=lambda r:(r['programme'],r['edition'],r['semester'],r['code'],r['subject']))
    with (SITE/'coverage.csv').open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(audit[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(audit)
    print('Coverage',len(audit),Counter(row['coverage'] for row in audit),flush=True)

if __name__=='__main__':
    main()
