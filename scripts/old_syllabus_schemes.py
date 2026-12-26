"""Read marks from aligned tables in the old programme overview PDFs."""
from collections import defaultdict
import re
import subprocess

COURSE_ROW = re.compile(r'^\s*\d+\s+([A-Z]{2,5})\s*(\d{3,5})\b')
NUMBER = re.compile(r'(?<!\w)\d+(?:\.\d+)?(?!\w)')
DURATION = re.compile(r'\bD(?:u|ua)r?a?tion\b|\bDuaration\b', re.I)
MARK_KEYS = ('theoryAssessment', 'theoryExamMarks', 'practicalAssessment', 'practicalExamMarks')


def centre(match):
    return (match.start() + match.end()) / 2


def infer_schemes(path):
    """Accept an aligned row only if independently parsed marks sum to its printed total."""
    source = subprocess.check_output(['pdftotext', '-layout', str(path), '-'], text=True)
    candidates = defaultdict(set)
    for page in source.split('\f'):
        lines = page.splitlines()
        for i, line in enumerate(lines):
            marks = list(re.finditer(r'\bMarks\b', line))
            if len(marks) != 4:
                continue
            nearby = lines[max(i - 5, 0):i + 2]
            durations = next((d for row in nearby if len(d := list(DURATION.finditer(row))) == 2), [])
            totals = next((m for row in nearby if (m := re.search(r'\bTotal\s+Remark\b', row))), None)
            if not durations or not totals:
                continue
            fields = [(centre(m), name, False) for m,name in zip(marks, MARK_KEYS)]
            fields += [(centre(m), name, True) for m,name in zip(durations, ('theoryExamHours','practicalExamHours'))]
            fields.append((totals.start()+2.5, 'totalMarks', False))
            for row in lines[i + 1:]:
                found = COURSE_ROW.match(row)
                if not found:
                    continue
                values = {}
                for num in NUMBER.finditer(row):
                    x = centre(num)
                    v = float(num[0])
                    if x < fields[0][0]-5:
                        continue
                    distance, key = min((abs(x - pos), name) for pos,name,hours in fields if not hours or v<=6)
                    hours = key.endswith('Hours')
                    if distance > 6 or key in values or (not hours and (v != int(v) or v>500)):
                        values.clear()
                        break
                    values[key] = num[0]
                total = values.get('totalMarks')
                if total and int(total) > 0 and sum(int(values.get(k,'0')) for k in MARK_KEYS) == int(total):
                    candidates[''.join(found.groups())].add(tuple(sorted(values.items())))
    return {code:dict(next(iter(data))) for code,data in candidates.items() if len(data)==1}
