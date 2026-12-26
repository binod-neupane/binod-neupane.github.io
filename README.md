# binod-neupane.com.np

The [IOE syllabus directory](https://binod-neupane.com.np/ioe-syllabus/) publishes semester and subject pages on GitHub Pages. Its JSON catalogue comes from the [IOE resources archive](https://github.com/binod-neupane/ioe-resources/tree/main/Website_Content/Syllabus).

To regenerate the pages from the checked-in catalogue, run `python3 scripts/build_syllabus.py`.

To refresh the catalogue and pages from a current local checkout of the archive, run `python3 scripts/build_syllabus.py --source-repo ../ioe-resources`. Commit the catalogue, generated pages and sitemap together. The PDF links point to the imported archive revision.

## Civil Engineering, new course

The Civil course page adds readable syllabi from its checked-in `syllabus.json`. The source file includes the official curriculum table, PDF transcription, and elective options. To refresh it with Python, install `lxml` and `PyMuPDF`, make `pdftotext` available, then run:

```sh
python3 scripts/import_civil_syllabuses.py --cache ../civil-source-cache
python3 scripts/build_syllabus.py
```

Use a fresh cache directory to check for changes at the source. Each course fragment contains the course code. Opening a fragment reveals the syllabus on the programme page.

## Programme syllabus pages

All programme editions use an inline syllabus catalogue. The [coverage log](ioe-syllabus/coverage.csv) links entries to their source and records text coverage, including missing documents, course outlines and scans that need review. Where the programme provides an exam table, the page shows its marks separately from the syllabus text.

To refresh the programme catalogues, install `lxml` and `PyMuPDF` and make `curl`, `pdftotext`, and `tesseract` available. Use the archive revision recorded in `ioe-syllabus/catalog.json` and a fresh cache for source changes:

```sh
python3 scripts/prepare_programme_sources.py --source-repo ../ioe-resources --cache ../syllabus-source-cache
python3 scripts/import_programme_syllabuses.py --source-repo ../ioe-resources --cache ../syllabus-source-cache
python3 scripts/build_syllabus.py
```

### Archived IOE Notes chapter marks

The old-course pages link to chapter allocations from archived IOE Notes subject pages when the curriculum supports the match. The chapter allocations are separate from the official theory and practical exam totals. The [review log](ioe-syllabus/ioenotes-marking-audit.csv) records the source pages, matches, and unresolved cases. The renderer uses the reviewed entries in `ioe-syllabus/chapter-marks.json`.

### Chapter marks from syllabus PDFs

The chapter-mark index covers both curriculum editions and uses the matching PDF where an allocation can be verified. The reviewed IOE Notes entries are preserved as a separate input for older courses. The [source verification log](ioe-syllabus/chapter-marks-verification.csv) and [conflict notes](ioe-syllabus/chapter-marks-conflicts.md) record the outcome of source checks.

To rebuild the chapter-mark index with the old PDF page-boundary checks, use the same archive checkout as the syllabus importer.

```sh
python3 scripts/extract_chapter_marks.py --archive ../ioe-resources
python3 scripts/build_syllabus.py
```
