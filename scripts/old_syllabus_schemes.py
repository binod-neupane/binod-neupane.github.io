"""Read marks from aligned tables in the old programme overview PDFs."""
from collections import defaultdict
from itertools import combinations
import re
import subprocess

COURSE_ROW = re.compile(r'^\s*\d+\s+([A-Z]{2,5})\s*(\d{3,5})\b')
NUMBER = re.compile(r'(?<!\w)\d+(?:\.\d+)?(?!\w)')
DURATION = re.compile(r'\bD(?:u|ua)r?a?tion\b|\bDuaration\b', re.I)
MARK_KEYS = ('theoryAssessment', 'theoryExamMarks', 'practicalAssessment', 'practicalExamMarks')


def centre(match):
    return (match.start() + match.end()) / 2


def assign_values(row, fields):
    fields = sorted(fields)
    numbers = [m for m in NUMBER.finditer(row) if centre(m) >= fields[0][0] - 5]
    if not numbers or len(numbers) > len(fields):
        return {}
    candidates = []
    for selected in combinations(fields, len(numbers)):
        values = {}
        score = 0
        for token, (position, key, hours) in zip(numbers, selected):
            distance = abs(centre(token) - position)
            value = float(token[0])
            if distance > 8 or (hours and value > 6) or (not hours and (value != int(value) or value > 500)):
                break
            score += distance
            values[key] = token[0]
        else:
            total = values.get('totalMarks')
            if not total or int(total) <= 0 or sum(int(values.get(k, '0')) for k in MARK_KEYS) != int(total):
                continue
            for part in ('theory', 'practical'):
                count = float(values.get(part + 'ExamHours', '0'))
                marks = int(values.get(part + 'ExamMarks', '0'))
                if count > 0 and not marks or marks > 0 and part + 'ExamHours' not in values:
                    break
            else:
                candidates.append((score, values))
    candidates.sort(key=lambda option: option[0])
    if not candidates or len(candidates) > 1 and candidates[1][0] - candidates[0][0] < 1:
        return {}
    return candidates[0][1]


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
            fields = [(centre(m) + offset, name, False) for m,name,offset in zip(marks, MARK_KEYS, (-1, 2, 4, 2))]
            fields += [(centre(m) + offset, name, True) for m,name,offset in zip(durations, ('theoryExamHours','practicalExamHours'), (0, 3))]
            fields.append((totals.start()+2.5, 'totalMarks', False))
            for row in lines[i + 1:]:
                found = COURSE_ROW.match(row)
                if not found:
                    continue
                if values := assign_values(row, fields):
                    candidates[''.join(found.groups())].add(tuple(sorted(values.items())))
    return {code:dict(next(iter(data))) for code,data in candidates.items() if len(data)==1}
