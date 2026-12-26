"""Render the checked-in programme catalogues as inline HTML."""
import json
import re
from html import escape

SECTION_HEADING = re.compile(
    r'^(?:course (?:description|objectives?|contents?|outcomes?)|'
    r'practical(?:s| work| exercises| approach)?|tutorials?|laboratory(?: work| exercises)?|'
    r'references?|evaluation(?: scheme| system| method)?|marking scheme|'
    r'internal assessment|final examination|project work)'
    r'(?:\s*\(\s*[^)]*hours?\s*\))?\s*:?\s*$', re.I
)
CHAPTER = re.compile(r'^\d{1,2}[.)]?\s{1,12}\D.*\(\s*[\d.–-]+\s*(?:hours?|hrs?\.?)\s*\)$', re.I)


def fragment(subject):
    code = re.sub(r'[^a-z0-9-]', '', subject['code'].lower())
    name = re.sub(r'[^a-z0-9]+', '-', subject['name'].lower()).strip('-')
    return f'{name}-{code}'


def read_catalog(path):
    return json.loads((path / 'syllabus.json').read_text())


def read_mark_reviews(site):
    return {
        (row['programme'], row['edition'], row['semester'], row['code']): row
        for row in json.loads((site / 'exam-mark-reviews.json').read_text())
    }


def apply_mark_review(subject, review):
    scheme = dict(subject.get('scheme', {}))
    scheme['theoryExamMarks'] = review['theoryExamMarks']
    for field in review.get('omitSchemeFields', []):
        scheme.pop(field, None)
    subject['scheme'] = scheme
    subject['markReview'] = review


def source_text(text):
    result = []
    for chunk in re.split(r'\n[ \t]*\n+', text.strip()):
        lines = [line.expandtabs().rstrip() for line in chunk.splitlines() if line.strip()]
        paragraph = []

        def flush():
            if not paragraph:
                return
            columns = [len(re.split(r'\s{3,}', line.strip())) for line in paragraph]
            if sum(n >= 3 for n in columns) >= 2:
                value = escape('\n'.join(paragraph))
                result.append(f'<div class="source-columns" tabindex="0" aria-label="Syllabus table"><pre>{value}</pre></div>')
            else:
                value = '<br>'.join(escape(line.strip()) for line in paragraph)
                result.append(f'<p>{value}</p>')
            paragraph.clear()

        for line in lines:
            label = line.strip()
            if SECTION_HEADING.fullmatch(label) or CHAPTER.fullmatch(label):
                flush()
                result.append(f'<h5>{escape(re.sub(r" {2,}", " ", label))}</h5>')
            else:
                paragraph.append(line)
        flush()

    return '\n'.join(result)


def pdf_link(url, label='Original syllabus PDF'):
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'


def scheme_html(scheme):
    pairs = (
        ('Credits', 'credits'), ('Lecture hours', 'lectureHours'), ('Tutorial hours', 'tutorialHours'),
        ('Practical hours', 'practicalHours'), ('Theory assessment', 'theoryAssessment'),
        ('Theory exam marks', 'theoryExamMarks'), ('Theory exam hours', 'theoryExamHours'),
        ('Practical assessment', 'practicalAssessment'), ('Practical exam marks', 'practicalExamMarks'),
        ('Practical exam hours', 'practicalExamHours'), ('Total marks', 'totalMarks'),
    )
    values = ''.join(
        f'<div><dt>{label}</dt><dd>{escape(scheme[key])}</dd></div>'
        for label, key in pairs if scheme.get(key, "") not in ('', '-')
    )
    return f'<h4>Teaching and marking scheme</h4><dl class="subject-scheme">{values}</dl>' if values else ''


def chapter_marks_html(scheme):
    if not scheme:
        return ''
    hours = bool(scheme['totalHours'])
    header_hours = '<th scope="col">Hours</th>' if hours else ''
    lines = []
    for row in scheme['rows']:
        chapter = escape(row['chapters'])
        time = f'<td>{escape(row["hours"])}</td>' if hours else ''
        lines.append(f'<tr><th scope="row">{chapter}</th>{time}<td>{escape(row["marks"])}</td></tr>')
    total_hours = f'<td>{escape(scheme["totalHours"])}</td>' if hours else ''
    source = escape(scheme['source'], quote=True)
    review = escape(scheme['verification']).rstrip('.')
    estimate = scheme.get('sourceKind') == 'estimate'
    title = 'Estimated marks by chapter' if estimate else 'Exam marks by chapter'
    table_label = 'Estimated chapter-wise marks' if estimate else 'Chapter-wise marks'
    marks_label = 'Estimated marks' if estimate else 'Marks'
    source_label = {
        'official': 'Syllabus PDF',
        'estimate': 'Teaching hours in syllabus PDF',
    }.get(scheme.get('sourceKind'), 'Archived IOE Notes source')
    return (
        f'<section class="chapter-marks"><h4>{title}</h4>'
        f'<table aria-label="{table_label}">'
        f'<thead><tr><th scope="col">Chapter or topic</th>{header_hours}<th scope="col">{marks_label}</th></tr></thead>'
        f'<tbody>{"".join(lines)}</tbody>'
        f'<tfoot><tr><th scope="row">Total</th>{total_hours}<td>{escape(scheme["totalMarks"])}</td></tr></tfoot>'
        f'</table><p class="subject-note">{review}. <a href="{source}">{source_label}</a></p></section>'
    )


def subject_panel(subject, programme, path, semester, used):
    coverage = subject.get('coverage')
    notes = {
        'ocr-text': 'This text was transcribed from a scan. Check the original for notation, figures, and any unclear words.',
        'outline-only': 'This source is a programme outline. A detailed syllabus is unavailable for this subject.',
        'scan-review': 'The scan needs text review. Use the source PDF for the complete syllabus.',
        'pdf-review': 'The text could not be matched reliably to this subject. Use the source PDF for the syllabus.',
        'unlinked': 'The official curriculum lists this subject, but it does not link a detailed syllabus PDF.',
    }
    name, code = escape(subject['name']), escape(subject['code'])
    anchor = fragment(subject)
    if anchor in used:
        anchor += f'-semester-{semester}'
    suffix = 2
    base = anchor
    while anchor in used:
        anchor = f'{base}-{suffix}'
        suffix += 1
    used.add(anchor)
    page_title = escape(f'{subject["name"]} Syllabus ({subject["code"]}) | IOE {programme}', quote=True)
    terms = escape(subject['name'] + ' ' + subject['code'], quote=True)
    scheme = scheme_html(subject['scheme']) if 'scheme' in subject else ''
    review = subject.get('markReview')
    review_note = ''
    if review:
        links = ' · '.join(pdf_link(url, label) for label, url in review['evidence'])
        review_note = f'<p class="subject-note">{escape(review["note"])} {links}</p>'
    if 'text' in subject:
        text = subject['text']
        if review:
            # The reviewed scheme and the source link replace the raw PDF marks table.
            text = re.sub(
                r'(?ms)^Final Exam[ \t]*\n.*?(?=^References[ \t]*$)',
                'Final Examination\nThe questions will cover all chapters in the syllabus.\n\n',
                text,
                count=1,
            )
        # The open panel already displays the title and code.
        compact_code = re.sub(r'\W', '', subject['code'])
        lines = text.splitlines()
        for i, line in enumerate(lines[:5]):
            if re.sub(r'\W', '', line) == compact_code:
                text = '\n'.join(lines[i + 1:])
                break
        content = '<h4>Full syllabus</h4>' + source_text(text)
    else:
        content = ''
    note = notes.get(coverage or ('unlinked' if not content else ''))
    if note:
        content = f'<p class="subject-note">{escape(note)}</p>' + content
    if source_note := subject.get('sourceNote'):
        content += f'<p class="subject-note">{escape(source_note)}</p>'
    if subject.get('archiveOnly'):
        content += '<p class="subject-note">This subject is in the archive under this code. See the official curriculum for the current programme listing.</p>'
    actions = [f'<a href="#{anchor}">Link to this subject</a>']
    if 'pdf' in subject:
        label = {'outline-only': 'Programme outline PDF', 'pdf-review': 'Linked source PDF'}.get(coverage, 'Original syllabus PDF')
        actions.append(pdf_link(subject['pdf'], label))
    if 'officialPdf' in subject and subject['officialPdf'] != subject.get('pdf'):
        actions.append(pdf_link(subject['officialPdf'], 'PDF on IOE website'))
    if 'supplementText' in subject:
        supplemental = source_text(subject['supplementText'])
        link = pdf_link(subject['supplementPdf'], 'Original micro-syllabus PDF')
        figures = ''.join(
            f'<figure><img loading="lazy" src="{path}figures/{escape(figure["file"], quote=True)}" '
            f'alt="{name} micro-syllabus diagram on page {figure["page"]}">'
            f'<figcaption>Micro-syllabus diagram, page {figure["page"]}</figcaption></figure>'
            for figure in subject.get('supplementFigures', [])
        )
        content += f'<details class="supplement"><summary>Micro-syllabus</summary>{supplemental}{figures}<p>{link}</p></details>'
    elif 'supplementPdf' in subject:
        actions.append(pdf_link(subject['supplementPdf'], 'Original micro-syllabus PDF'))
    return f"""
      <details class="filter-item syllabus-subject" id="{anchor}" data-search="{terms}" data-subject-title="{page_title}">
        <summary><h3>{name}</h3><span class="subject-code">{code}</span></summary>
        <div class="subject-content">
          <div class="subject-actions">{''.join(actions)}</div>
          {scheme}{review_note}{chapter_marks_html(subject.get('chapterMarks'))}
          {content}
        </div>
      </details>"""


def sections(catalog, programme, path):
    result = []
    used = set()
    for term in catalog['semesters']:
        semester = term['semester']
        subjects = []
        for subject in term['subjects']:
            if 'options' in subject:
                title = escape(subject['name'])
                codes = escape(subject['code'])
                link = pdf_link(subject['pdf'], f'{subject["name"]} source PDF')
                panels = ''.join(subject_panel(option, programme, path, semester, used) for option in subject['options'])
                subjects.append(f"""
      <details class="elective-group" data-elective>
        <summary><h3>{title}</h3><span class="subject-code">{codes}</span></summary>
        <div class="elective-intro">{scheme_html(subject.get('scheme', {}))}<p>{link}</p></div>
        <div class="elective-options">{panels}</div>
      </details>""")
            else:
                subjects.append(subject_panel(subject, programme, path, semester, used))
        semester_pdf = pdf_link(term['pdf'], 'Semester PDF') if term.get('pdf') else ''
        result.append(f"""
      <section class="semester inline-semester" id="semester-{semester}" data-semester>
        <div class="semester-top"><h2>Semester {semester}</h2>{semester_pdf}</div>
        {''.join(subjects)}
      </section>""")
    return result


def structured_data(catalog, domain, path, name, title, description):
    canonical = domain + path
    return {
        '@context': 'https://schema.org',
        '@graph': [
            {'@type': 'CollectionPage', '@id': canonical, 'name': title, 'description': description,
             'url': canonical, 'inLanguage': 'en', 'citation': catalog['source']},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'IOE Syllabus', 'item': domain + '/ioe-syllabus/'},
                {'@type': 'ListItem', 'position': 2, 'name': name, 'item': canonical},
            ]},
        ],
    }
