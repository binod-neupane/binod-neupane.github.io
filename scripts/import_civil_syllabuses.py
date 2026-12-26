#!/usr/bin/env python3
"""Build the revised Civil Engineering text catalogue from official IOE sources."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

import fitz
from lxml import html

SOURCE = 'https://ioe.tu.edu.np/pages/civil-engineering-curriculum-structure-2583'
OUTPUT = Path(__file__).resolve().parents[1] / 'ioe-syllabus/civil-engineering/new/syllabus.json'
FIELDS = (
    ('credits', 3), ('lectureHours', 4), ('tutorialHours', 5), ('practicalHours', 6),
    ('theoryAssessment', 8), ('theoryExamHours', 9), ('theoryExamMarks', 10),
    ('practicalAssessment', 11), ('practicalExamHours', 12), ('practicalExamMarks', 13), ('totalMarks', 14),
)
FIGURES = OUTPUT.parent / 'figures'
COURSE_CODE = re.compile(r'^ENCE\s+(\d{3})$', re.I)


def clean(value):
    return ' '.join(value.split())


def fetch(url, directory):
    file = directory / Path(urlparse(url).path).name
    if not file.exists():
        with urlopen(url, timeout=30) as response:
            file.write_bytes(response.read())
    return file


def download_pdf(url, directory):
    if not url.startswith('https://portal.tu.edu.np/downloads/'):
        raise ValueError(f'Unexpected PDF source: {url}')
    path = fetch(url, directory)
    if not path.read_bytes().startswith(b'%PDF-'):
        raise ValueError(f'Invalid PDF: {url}')
    raw = subprocess.check_output(['pdftotext', '-layout', str(path), '-'], text=True)
    if len(raw.strip()) < 200 or '\ufffd' in raw:
        raise ValueError(f'Source needs text review: {url}')
    # Word-exported symbols verified in the official micro-syllabuses.
    raw = raw.translate(str.maketrans({'\uf067': 'γ', '\uf0b0': '°', '\uf076': '•'}))
    return raw.split('\f'), sha256(path.read_bytes()).hexdigest()


def syllabus_text(pages):
    return '\n\n'.join(page.rstrip() for page in pages if page.strip())


def elective_options(pages, source, code_range):
    first, last = (int(code) for code in re.findall(r'\d{3}', code_range))
    headings = []
    for page_number, page in enumerate(pages, 1):
        lines = [clean(line) for line in page.splitlines() if line.strip()]
        for i, line in enumerate(lines[1:5], 1):
            match = COURSE_CODE.fullmatch(line)
            if match and first <= int(match[1]) <= last:
                title = ' '.join(lines[:i])
                if title == title.upper():
                    title = re.sub(r'\b(?:Gis|Bim|Cad|Rcc)\b', lambda m: m[0].upper(), title.title())
                headings.append((page_number, title, f'ENCE {match[1]}'))
                break
    if not headings or headings[0][0] != 1 or len({c for _, _, c in headings}) != len(headings):
        raise ValueError(f'Unexpected elective headings: {code_range}')
    return [
        {'name': name, 'code': code, 'pdf': f'{source}#page={start}',
         'text': syllabus_text(pages[start - 1:end - 1])}
        for (start, name, code), end in zip(headings, [*[p for p, _, _ in headings[1:]], len(pages) + 1])
    ]



def supplement_figures(pdf, code):
    figures = []
    with fitz.open(pdf) as document:
        for number, page in enumerate(document, 1):
            for position, image in enumerate(page.get_image_info(), 1):
                FIGURES.mkdir(exist_ok=True)
                filename = f'{code.lower().replace(" ", "")}-page-{number}-figure-{position}.png'
                pixels = page.get_pixmap(clip=fitz.Rect(image['bbox']), matrix=fitz.Matrix(2, 2), alpha=False)
                pixels.save(FIGURES / filename)
                figures.append({'file': filename, 'page': number, 'figure': position})
    return figures

def courses(document):
    semesters = []
    for table in document.xpath('//table'):
        subjects = []
        for row in table.xpath('.//tr'):
            cells = row.xpath('./td')
            if len(cells) != 16 or not clean(cells[0].text_content()).isdigit():
                continue
            urls = cells[2].xpath('.//a/@href')
            supplements = cells[15].xpath('.//a/@href')
            item = {
                'name': clean(cells[2].text_content()).rstrip('*'),
                'code': clean(cells[1].text_content()),
                'scheme': {key: clean(cells[column].text_content()) for key, column in FIELDS},
            }
            if urls:
                item['pdf'] = urls[0]
            if supplements:
                item['supplementPdf'] = supplements[0]
            subjects.append(item)
        if subjects:
            semesters.append({'semester': len(semesters) + 1, 'subjects': subjects})
    if len(semesters) != 8:
        raise ValueError('Expected eight official curriculum tables')
    return semesters


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', required=True, type=Path, help='Directory for the official HTML and PDFs')
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    html_file = fetch(SOURCE, args.cache)
    semesters = courses(html.parse(str(html_file)))
    urls = sorted({item[ch] for term in semesters for item in term['subjects']
                   for ch in ('pdf', 'supplementPdf') if ch in item})
    with ThreadPoolExecutor(max_workers=8) as pool:
        files = dict(zip(urls, pool.map(lambda url: download_pdf(url, args.cache), urls)))
    for term in semesters:
        for item in term['subjects']:
            if source := item.get('pdf'):
                pages, digest = files[source]
                item['sourceSha256'] = digest
                identity = re.sub(r'\W', '', item['code'])
                if '-' in item['code']:
                    item['options'] = elective_options(pages, source, item['code'])
                else:
                    if identity not in re.sub(r'[^A-Za-z0-9]', '', ''.join(pages)[:900]):
                        raise ValueError(f'Missing course code {item["code"]} in {source}')
                    item['text'] = syllabus_text(pages)
            if supplement := item.get('supplementPdf'):
                item['supplementText'] = syllabus_text(files[supplement][0])
                images = supplement_figures(fetch(supplement, args.cache), item['code'])
                if images:
                    item['supplementFigures'] = images
    data = {'source': SOURCE, 'semesters': semesters}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    print('Course rows by semester:', [len(term['subjects']) for term in semesters])
    print('Official PDFs:', len(files), 'elective options:',
          sum(len(item.get('options', [])) for term in semesters for item in term['subjects']))


if __name__ == '__main__':
    main()
