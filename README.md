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
