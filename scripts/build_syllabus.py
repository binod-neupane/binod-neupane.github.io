#!/usr/bin/env python3
"""Refresh the catalogue from ioe-resources and render the GitHub Pages directory."""
import argparse
import csv
import json
import re
import subprocess
from collections import defaultdict
from html import escape
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree as ET

import syllabus_detail

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / 'ioe-syllabus'
DOMAIN = 'https://binod-neupane.com.np'
PREFIX = '/ioe-syllabus/'
ARCHIVE = 'https://raw.githubusercontent.com/binod-neupane/ioe-resources/'
OFFICIAL = {
    'new': 'https://ioe.tu.edu.np/pages/bachelor-2594',
    'old': 'https://ioe.tu.edu.np/pages/bachelor-2009-curriculum-3146',
}
LABEL = {'new': 'New course', 'old': 'Old course'}

def slug(value):
    return re.sub(r'[^a-z0-9]+', '-', value.lower()).strip('-')

def html(value):
    return escape(str(value), quote=True)

def pdf_url(revision, path):
    return ARCHIVE + revision + '/' + quote(path)

def import_catalog(repo):
    revision = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()
    programs = defaultdict(dict)
    paths = set()
    for curriculum in LABEL:
        path = f'Website_Content/Syllabus/{curriculum}/Index.csv'
        official_csv = subprocess.check_output(['git', '-C', str(repo), 'show', f'{revision}:{path}'], text=True)
        for row in csv.DictReader(official_csv.splitlines()):
            terms = programs[row['program']].setdefault(curriculum, {})
            part = terms.setdefault(int(row['term']), {'semester': int(row['term']), 'subjects': []})
            paths.add(row['syllabus_pdf'])
            subject = {
                'name': row['subject'], 'code': row['subject_code'],
                'pdf': pdf_url(revision, row['syllabus_pdf']),
            }
            if row['detail']:
                subject['detail'] = row['detail']
            if row['official_source']:
                subject['officialSource'] = row['official_source']
            if row['semester_pdf']:
                paths.add(row['semester_pdf'])
                part['pdf'] = pdf_url(revision, row['semester_pdf'])
            part['subjects'].append(subject)
    tracked = set(subprocess.check_output(['git', '-C', str(repo), 'ls-tree', '-r', '--name-only', '-z', revision], text=True).split('\0'))
    if missing := paths - tracked:
        raise ValueError(f'Syllabus PDFs missing from archive revision: {sorted(missing)}')
    return {
        'archiveRevision': revision,
        'officialSources': OFFICIAL,
        'programmes': [
            {'name': name, 'slug': slug(name),
             'curricula': {kind: [term for _, term in sorted(terms.items())] for kind, terms in curricula.items()}}
            for name, curricula in sorted(programs.items())
        ],
    }

def page(title, desc, path, content, schema=None):
    canonical = DOMAIN + path
    structured = ''
    if schema:
        payload = json.dumps(schema, ensure_ascii=False).replace('<', r'\u003c')
        structured = f'  <script type="application/ld+json">{payload}</script>\n'
    markup = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html(title)}</title>
  <meta name="description" content="{html(desc)}">
  <link rel="canonical" href="{html(canonical)}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="{html(title)}">
  <meta property="og:description" content="{html(desc)}">
  <meta property="og:url" content="{html(canonical)}">
  <meta name="theme-color" content="#16473a">
{structured}  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&amp;family=Manrope:wght@500;600;700;800&amp;display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{PREFIX}assets/syllabus.css">
  <script defer src="{PREFIX}assets/filter.js"></script>
</head>
<body>
  <a href="#main" class="skip">Skip to content</a>
  <header class="topbar">
    <div class="wrap bar-inner">
      <a href="{PREFIX}" class="wordmark"><span class="brand-mark">IOE</span> Syllabus</a>
      <nav aria-label="Main navigation"><a href="{PREFIX}#programmes">Programmes</a><a href="/">Binod Neupane <span class="arrow" aria-hidden="true"></span></a></nav>
    </div>
  </header>
  <main id="main">{content}</main>
  <footer><div class="wrap foot-inner">
    <p>IOE Syllabus <span>Tribhuvan University</span></p>
    <nav aria-label="Syllabus sources">
      <a href="{OFFICIAL['new']}">Official new curriculum</a>
      <a href="{OFFICIAL['old']}">Official old curriculum</a>
    </nav>
  </div></footer>
</body>
</html>
"""
    return "\n".join(line.rstrip() for line in markup.splitlines()) + "\n"

def landing(programmes):
    cards = []
    for programme in programmes:
        name = programme['name']
        path = PREFIX + programme['slug'] + '/'
        links = ''.join(
            f'<a href="{path}{kind}/" aria-label="{html(LABEL[kind] + " syllabus for " + name)}">{LABEL[kind]} <span class="arrow" aria-hidden="true"></span></a>'
            for kind in LABEL if kind in programme['curricula']
        )
        cards.append(f'<li class="programme filter-item" data-search="{html(name)}">'
                     f'<h3>{html(name)}</h3><div class="card-links">{links}</div></li>')
    return f"""
    <section class="hero landing-hero">
      <div class="wrap hero-inner">
        <p class="eyebrow">Institute of Engineering · Tribhuvan University</p>
        <h1>IOE syllabus</h1>
        <p class="intro">Read semester-wise syllabuses for the new and old bachelor’s curricula across {len(programmes)} engineering and architecture programmes.</p>
        <a class="hero-action" href="#programmes">Browse programmes <span aria-hidden="true">↓</span></a>
      </div>
    </section>
    <section class="wrap directory" id="programmes" data-directory>
      <div class="section-top"><h2>Programmes</h2>
        <div class="search" hidden><label for="programme-query">Find a programme</label>
          <input id="programme-query" type="search" placeholder="e.g. Civil Engineering" autocomplete="off" data-filter>
        </div>
      </div>
      <ul class="programmes" role="list">{''.join(cards)}</ul>
      <p class="empty" hidden data-empty>No programmes match your search.</p>
      <p class="coverage-link"><a href="{PREFIX}coverage.csv">Syllabus sources and coverage (CSV)</a>
      · <a href="{PREFIX}ioenotes-marking-audit.csv">IOE Notes marking review (CSV)</a>
      · <a href="{PREFIX}chapter-marks-verification.csv">Chapter-mark verification (CSV)</a></p>
    </section>"""

def course(programme, curriculum, inline_catalog):
    name, programme_slug = programme['name'], programme['slug']
    base_path = PREFIX + programme_slug + '/'
    path = base_path + curriculum + '/'
    links = []
    for kind, label in LABEL.items():
        if kind in programme['curricula']:
            current = ' aria-current="page"' if kind == curriculum else ''
            links.append(f'<a href="{base_path}{kind}/"{current}>{label}</a>')
    tab_links = ''.join(links)
    shortcuts = ''.join(f'<a href="#semester-{term["semester"]}">{term["semester"]}</a>'
                        for term in inline_catalog['semesters'])
    source = html(inline_catalog['source'])
    note = ('<p class="course-source">Choose a semester, then tap a subject to read its available syllabus. '
            f'<a href="{source}">Official IOE curriculum</a></p>')
    if overview := inline_catalog.get('programmeOverview'):
        note += f'<p class="course-source"><a href="{html(overview)}">Programme overview PDF</a></p>'
    semesters = syllabus_detail.sections(inline_catalog, name, path)
    return f"""
    <section class="hero course-hero"><div class="wrap hero-inner">
      <nav aria-label="Breadcrumb" class="breadcrumb"><a href="{PREFIX}">IOE syllabus</a> <span aria-hidden="true">/</span> {html(name)}</nav>
      <h1>{html(name)} syllabus</h1>
      <p class="intro">{LABEL[curriculum]} · Institute of Engineering, Tribhuvan University</p>
      <nav class="curricula" aria-label="Curriculum">{tab_links}</nav>
    </div></section>
    <div class="wrap course-body" data-directory>
      {note}
      <div class="section-top course-tools">
        <nav class="shortcuts" aria-label="Jump to semester"><span>Semester</span>{shortcuts}</nav>
        <div class="search" hidden><label for="subject-query">Find a subject</label>
          <input id="subject-query" type="search" placeholder="Subject name or code" autocomplete="off" data-filter>
        </div>
      </div>
      <p class="empty" hidden data-empty>No subjects match your search.</p>
      {''.join(semesters)}
    </div>"""

def render(catalog):
    mark_reviews = syllabus_detail.read_mark_reviews(SITE)
    marks = json.loads((SITE / 'chapter-marks.json').read_text())
    chapter_marks = {(row['programme'], row.get('edition', 'old'), row['semester'], row['code'], row['name']): row
                     for row in marks}
    pages = ['/']
    listing = catalog['programmes']
    desc = 'Browse Tribhuvan University IOE syllabuses by programme and semester. Read old and new engineering and architecture course outlines online.'
    (SITE / 'index.html').write_text(page('IOE Syllabus | New and Old Courses by Semester', desc, PREFIX, landing(listing)))
    pages.append(PREFIX)
    for program in listing:
        for curriculum in program['curricula']:
            relative = f'{program["slug"]}/{curriculum}/'
            target = SITE / relative
            target.mkdir(parents=True, exist_ok=True)
            name = program['name']
            title = f'IOE {name} Syllabus | {LABEL[curriculum]}'
            desc = f'Read the {LABEL[curriculum].lower()} IOE {name} syllabus by semester. Find subject codes, curriculum details and source PDFs.'
            if program['slug'] == 'aerospace-engineering' and curriculum == 'old':
                desc = 'Browse the old IOE Aerospace Engineering course outline by semester, with subject codes and links to the Pulchowk Campus outline PDF.'
            path = PREFIX + relative
            inline_catalog = syllabus_detail.read_catalog(target)
            for term in inline_catalog['semesters']:
                for group in term['subjects']:
                    for subject in group.get('options', [group]):
                        key = (program['slug'], curriculum, term['semester'], subject['code'], subject['name'])
                        if review := mark_reviews.get(key[:4]):
                            syllabus_detail.apply_mark_review(subject, review)
                        if chapter := chapter_marks.get(key):
                            subject['chapterMarks'] = chapter
            schema = syllabus_detail.structured_data(inline_catalog, DOMAIN, path, f'{name}, {LABEL[curriculum].lower()}', title, desc)
            (target / 'index.html').write_text(page(title, desc, path, course(program, curriculum, inline_catalog), schema))
            pages.append(path)
    ET.register_namespace('', 'http://www.sitemaps.org/schemas/sitemap/0.9')
    ns = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
    root = ET.Element(ns+'urlset')
    for path in pages:
        ET.SubElement(ET.SubElement(root, ns+'url'), ns+'loc').text = DOMAIN + path
    ET.indent(root)
    ET.ElementTree(root).write(ROOT/'sitemap.xml', encoding='utf-8', xml_declaration=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-repo', type=Path, help='Local ioe-resources checkout to refresh the JSON from')
    args = parser.parse_args()
    SITE.mkdir(exist_ok=True)
    filename = SITE / 'catalog.json'
    if args.source_repo:
        catalog = import_catalog(args.source_repo)
        filename.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n')
    else:
        catalog = json.loads(filename.read_text())
    render(catalog)

if __name__ == '__main__':
    main()
