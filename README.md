# binod-neupane.com.np

The [IOE syllabus directory](https://binod-neupane.com.np/ioe-syllabus/) publishes semester and subject pages on GitHub Pages. Its JSON catalogue comes from the [IOE resources archive](https://github.com/binod-neupane/ioe-resources/tree/main/Website_Content/Syllabus).

To regenerate the pages from the checked-in catalogue, run `python3 scripts/build_syllabus.py`.

To refresh the catalogue and pages from a current local checkout of the archive, run `python3 scripts/build_syllabus.py --source-repo ../ioe-resources`. Commit the catalogue, generated pages and sitemap together. The PDF links point to the imported archive revision.
