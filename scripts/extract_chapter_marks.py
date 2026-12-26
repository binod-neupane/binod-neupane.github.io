#!/usr/bin/env python3
"""Read explicit exam allocations from the checked-in syllabus transcriptions."""
import argparse
import csv
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
import subprocess
from urllib.parse import unquote, urlsplit

from syllabus_detail import read_mark_reviews

SITE = Path(__file__).resolve().parents[1] / 'ioe-syllabus'
NUM = r'\d+(?:\.\d+)?'
MARK = rf'{NUM}(?:\s*(?:or|\+)\s*{NUM})*'
GROUP = r'\d{1,2}\.?(?:(?:\s*,\s*(?:and\s+)?|\s*[–&-]\s*|\s+and\s+)\d{1,2}\.?)*'
HEADER = re.compile(r'(?i)\b(chapters?|units?)\b\s+(?:hours?|hrs\.?)\s+\*?marks?\b')
TOPIC_HEADER = re.compile(r'(?i)^units?\s+chapters?\s+topics?\s+marks?$')
ROW = re.compile(rf'(?i)^({GROUP}|total)\s+({NUM}|[-–])\s+({MARK}|covered only during internal evaluation)\s*\*?$')
TOTALS = {20, 25, 30, 40, 50, 60, 75, 80, 100}


def fmt(value):
    return format(value.normalize(), 'f')


def clean(value):
    return ' '.join(value.replace('‐', '-').replace('−', '–').split())


def points(value):
    if value == 'Internal assessment only':
        return {Decimal(0)}
    return {sum(Decimal(n) for n in re.findall(NUM, part)) for part in re.split(r'\s+or\s+', value, flags=re.I)}


def finish(rows, declared, expected, show_hours):
    if not 2 <= len(rows) <= 25:
        return None
    choices = {Decimal(0)}
    for row in rows:
        choices = {a + b for a in choices for b in points(row['marks'])}
    if expected and all(Decimal(x) not in choices for x in expected):
        return None
    if declared is not None:
        if declared not in choices or (expected and str(fmt(declared)) not in expected):
            return None
        total = declared
    elif len(choices) == 1 and expected:
        total = next(iter(choices))
    else:
        return None
    if total not in TOTALS:
        return None
    return {'rows': rows, 'totalHours': fmt(sum((Decimal(x['hours']) for x in rows if x['hours'] not in ('-', '–')), Decimal(0))) if show_hours else '',
            'totalMarks': fmt(total)}


def chapter_tables(text, expected):
    lines = [clean(line) for line in text.splitlines() if line.strip()]
    no_marks = re.compile(rf'^({GROUP})\s+({NUM})$')
    part_label = re.compile(r'(?i)^part\s+([a-z]|[ivx]+)(?:\s*:.*)?$')
    for i, line in enumerate(lines):
        if not HEADER.match(line):
            continue
        rows, used = [], set()
        declared = None
        part = ''
        j = i+1
        while j < min(i+38,len(lines)):
            line = lines[j]
            j += 1
            if HEADER.match(line):
                continue
            if section := part_label.fullmatch(line):
                part = f'Part {section[1].upper()} · '
                continue
            match = ROW.fullmatch(line)
            if match:
                label, hours, marks = match.groups()
            elif (pair := no_marks.fullmatch(line)) and j+1<len(lines) and re.fullmatch(MARK,lines[j]) and (second := no_marks.fullmatch(lines[j+1])):
                # A vertically centred mark between two hour rows is a merged cell.
                label = pair[1] + ', ' + second[1]
                hours = fmt(Decimal(pair[2]) + Decimal(second[2]))
                marks = lines[j]
                j += 2
            else:
                break
            if label.lower() == 'total':
                if re.fullmatch(NUM, marks) and sum(Decimal(r['hours']) for r in rows if r['hours'] not in ('-', '–')) == Decimal(hours):
                    declared = Decimal(marks)
                else:
                    rows.clear()
                break
            ids = {(part, value) for value in re.findall(r'\d+', label)}
            if not ids or (ids & used and hours not in ('-', '–')):
                rows.clear()
                break
            if hours not in ('-', '–'):
                used.update(ids)
            if marks.lower().startswith('covered only'):
                marks = 'Internal assessment only'
            rows.append({'chapters': part + label.rstrip('.'), 'hours': hours, 'marks': marks})
        if result := finish(rows, declared, expected, True):
            yield result


def detailed_tables(text, expected):
    # The flattened layout of some old PDFs spells out the header and every cell
    # on separate lines. The same scheme may also appear with aligned columns.
    raw = [line for line in text.splitlines() if line.strip()]
    lines = [clean(line) for line in raw]
    for i, line in enumerate(lines):
        flat = [s.lower().rstrip('*') for s in lines[i:i+4]] in (
            ['unit', 'chapter', 'topics', 'marks'], ['unit', 'chapters', 'topics', 'marks'])
        if not flat and not TOPIC_HEADER.fullmatch(line):
            continue
        rows = []
        declared = None
        if flat or (i+1 < len(lines) and re.fullmatch(r'\d{1,2}', lines[i+1])):
            j = i + (4 if flat else 1)
            while j < min(len(lines),i+100):
                if lines[j].lower() == 'total':
                    if j+1 < len(lines) and re.fullmatch(NUM, lines[j+1]):
                        declared = Decimal(lines[j+1])
                    break
                chunk = lines[j:j+4]
                if len(chunk) != 4:
                    break
                unit, chapter, topic, marks = chunk
                if not re.fullmatch(r'\d{1,2}',unit) or int(unit) != len(rows)+1 or not re.fullmatch(GROUP,chapter) or not re.fullmatch(MARK,marks):
                    break
                rows.append({'chapters': f'Unit {unit} — Chapter {chapter} · {topic}', 'hours':'','marks':marks})
                j += 4
        else:
            for line in raw[i+1:i+36]:
                fields = [clean(col) for col in re.split(r'\s{2,}',line.strip())]
                if len(fields)==2 and fields[0].lower()=='total' and re.fullmatch(NUM,fields[1]):
                    declared=Decimal(fields[1])
                    break
                if len(fields)!=4:
                    break
                unit, chapter, topic, marks=fields
                if not re.fullmatch(r'\d{1,2}',unit) or int(unit)!=len(rows)+1 or not re.fullmatch(GROUP,chapter) or not re.fullmatch(MARK,marks):
                    break
                rows.append({'chapters':f'Unit {unit} — Chapter {chapter} · {topic}','hours':'','marks':marks})
        # Without an explicit total, a partial extraction of a flat table is ambiguous.
        if declared is not None and (result := finish(rows, declared, expected, False)):
            yield result


def signature(table):
    def pack(row):
        return re.sub(r'[^a-z0-9]+','',row['chapters'].lower()), row['hours'], row['marks']
    return tuple(pack(r) for r in table['rows']), table['totalMarks']


def key(row):
    return (row['programme'], row.get('edition','old'), row['semester'], row['code'], row['name'])


def expected_marks(scheme):
    return {fmt(Decimal(v))
            for v in (scheme.get('theoryExamMarks'), scheme.get('practicalExamMarks')) if v and re.fullmatch(NUM,v) and Decimal(v)>0}


def course_rows():
    reviews = read_mark_reviews(SITE)
    for file in sorted(SITE.glob('*/*/syllabus.json')):
        programme, edition = file.parent.parent.name, file.parent.name
        for term in json.loads(file.read_text())['semesters']:
            for row in term['subjects']:
                for s in row.get('options',[row]):
                    identity = (programme, edition, term['semester'], s['code'], s['name'])
                    scheme = dict(s.get('scheme') or row.get('scheme', {}))
                    review = reviews.get(identity[:4])
                    if review:
                        scheme['theoryExamMarks'] = review['theoryExamMarks']
                    yield identity, s, expected_marks(scheme), review


def old_pdf_text(source, code, archive):
    if archive is None or not source.startswith('https://raw.githubusercontent.com/binod-neupane/ioe-resources/'):
        return ''
    import fitz
    from import_programme_syllabuses import chapter_starts, code_key

    path = archive / unquote(urlsplit(source).path).split('/', 4)[4]
    if not path.is_file():
        return ''
    cropped = {}
    with fitz.open(path) as pdf:
        rectangles = [(p.rect.width, p.rect.height) for p in pdf]
        for n, page in enumerate(pdf, 1):
            if page.cropbox != page.mediabox and page.rect.width <= page.rect.height * 1.23:
                cropped[n] = page.get_text(clip=page.rect, sort=True)
    if cropped or any(w > 1.23 * h for w, h in rectangles):
        parts = []
        for n, (w, h) in enumerate(rectangles, 1):
            if n in cropped:
                parts.append(cropped[n])
                continue
            cells = [(0, round(w))]
            if w > 1.23 * h:
                middle = round(w/2)
                cells = [(0, middle), (middle, round(w)-middle)]
            for x, width in cells:
                command = ['pdftotext', '-layout', '-f', str(n), '-l', str(n),
                           '-x', str(x), '-W', str(width), '-H', str(round(h)), str(path), '-']
                parts.append(subprocess.check_output(command, text=True))
        raw = '\n\n'.join(parts)
    else:
        raw = subprocess.check_output(['pdftotext','-layout',str(path),'-'],text=True)
    lines, starts = chapter_starts(raw)
    expected = code_key(code)
    for i, (start, label) in enumerate(starts):
        if expected == label:
            end = next((point for point, other in starts[i+1:] if other != expected), len(lines))
            return '\n'.join(lines[start:end])
    return ''


def estimate_from_hours(table, exam_marks):
    hours = [Decimal(row['hours']) for row in table['rows']]
    total_hours = sum(hours)
    # Distribute the remaining whole marks by largest remainder, in syllabus order on ties.
    quotas = [divmod(h * exam_marks, total_hours) for h in hours]
    marks = [int(whole) for whole, _ in quotas]
    priority = sorted(range(len(quotas)), key=lambda index: quotas[index][1], reverse=True)
    for index in priority[:exam_marks - sum(marks)]:
        marks[index] += 1
    return {
        'rows': [{**row, 'marks': str(mark)} for row, mark in zip(table['rows'], marks)],
        'totalHours': table['totalHours'], 'totalMarks': str(exam_marks),
    }


def build(secondary=None, archive=None):
    marks = {}
    if secondary is None:
        secondary = json.loads((SITE/'ioenotes-chapter-marks.json').read_text())
    inherited = {key(m):m for m in secondary}
    audit = []
    for identity, subject, expected, review in course_rows():
        programme, edition, semester, code, name = identity
        source = subject.get('pdf','')
        text = subject.get('text','')
        existing = inherited.get(identity)
        row = dict(zip(('programme','edition','semester','code','name'),identity))
        row.update(source=source, curriculum_exam_marks=' / '.join(sorted(expected)), official_total='', secondary_total=existing['totalMarks'] if existing else '',
                   secondary_source=existing['source'] if existing else '', decision='')
        tables = {}
        conflicting_tables = {}
        match_code = re.sub(r'\W','',code).upper() in re.sub(r'\W','',text[:1100]).upper()
        if source and match_code and subject.get('coverage') not in ('ocr-text','scan-review'):
            if edition == 'old':
                text = old_pdf_text(source, code, archive) or text
            for t in (*chapter_tables(text, expected), *detailed_tables(text, expected)):
                tables[signature(t)] = t
            if expected:
                conflicting_tables = {
                    signature(t): t for t in (*chapter_tables(text, set()), *detailed_tables(text, set()))
                    if t['totalMarks'] not in expected
                }
        if len(tables)==1:
            table = next(iter(tables.values()))
            row['official_total'] = table['totalMarks']
            if existing:
                row['decision'] = 'Official table corroborates secondary source' if signature(existing)==signature(table) else 'Official table takes precedence over secondary allocation'
            else:
                row['decision'] = 'Verified from syllabus PDF'
            marks[identity] = {**dict(zip(('programme','edition','semester','code','name'),identity)), **table,
                               'source':source, 'sourceKind':'official',
                               'verification':'Chapter allocation printed in the matching syllabus PDF'}
        elif len(tables)>1:
            row['decision'] = 'Conflicting tables in syllabus held for review'
        elif conflicting_tables:
            row['official_total'] = ' / '.join(sorted({t['totalMarks'] for t in conflicting_tables.values()}))
            row['decision'] = 'Syllabus table and curriculum exam total conflict'
            if review and review.get('estimateFromHours') and len(conflicting_tables) == 1:
                table = next(iter(conflicting_tables.values()))
                if table['totalHours'] and all(re.fullmatch(NUM, r['hours']) and Decimal(r['hours']) > 0
                                               for r in table['rows']):
                    estimate = estimate_from_hours(table, int(review['theoryExamMarks']))
                    marks[identity] = {
                        **dict(zip(('programme','edition','semester','code','name'), identity)), **estimate,
                        'source': source, 'sourceKind': 'estimate',
                        'verification': 'Unofficial study estimate based on each chapter group’s share of the published teaching hours',
                    }
                    row['decision'] += '. Hour-based study estimate displayed'
        elif existing:
            row['decision'] = 'Previously verified secondary source retained'
            marks[identity] = {**existing, 'edition':edition, 'sourceKind':'ioenotes'}
        elif re.search(r'(?i)marks? distribution|evaluation schemes?',text):
            row['decision'] = 'Evaluation reference needs manual review'
        else:
            row['decision'] = 'No verifiable published chapter allocation located'
        if review:
            row['decision'] += '. ' + review['note']
        audit.append(row)
    return list(marks.values()), audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='Local ioe-resources archive used to check old PDF page boundaries')
    args = parser.parse_args()
    rows, audit = build(archive=args.archive)
    (SITE/'chapter-marks.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
    with (SITE/'chapter-marks-verification.csv').open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(audit[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(audit)
    print(Counter((r['edition'],r['sourceKind']) for r in rows))
    print(Counter(r['decision'] for r in audit))

if __name__=='__main__':
    main()
