# Evaluation documentation builds

The checked-in snapshots contain framework configuration, public judge templates,
source fingerprints and aggregate historical inventory. They contain no saved
conversation payloads, credentials or per-user memory. Dates and package versions
identify the documentation snapshot, rather than querying the running application.

Build the current implementation guide with ReportLab:

```sh
python scripts/build_eval_framework_document.py
```

Set `ASTER_REPORT_FONT_DIR` to a directory containing `Ubuntu-R.ttf`, `Ubuntu-M.ttf`,
`Ubuntu-B.ttf` and `SourceCodePro-Regular.ttf` when the bundled fonts are unavailable.
`ASTER_EVAL_FRAMEWORK_SNAPSHOT` selects a different framework snapshot. The older
technical report uses `scripts/build_eval_report.py`, `ASTER_EVAL_REPORT_SNAPSHOT`,
and `Ubuntu-L.ttf` / `SourceCodePro-Medium.ttf` for its body and code styles.

Build the native 4800x2700 SVG and PNG with Node.js and `sharp`:

```sh
node scripts/build_eval_architecture.mjs
```

`ASTER_SHARP_MODULE` may point to an installed Sharp module; otherwise normal Node
resolution is tried before the optional bundled Codex runtime location. Outputs
are under `output/architecture`. The vector PDF is included as a separate export.
Couchbase labels describe the requested target architecture; the running memory
and evaluation databases continue to use SQLite and the committed migration code.
