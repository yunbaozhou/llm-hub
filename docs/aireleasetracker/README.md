# AI Release Tracker source snapshot

This directory documents the local source snapshot collected from
`https://aireleasetracker.com` on 2026-10-20.

## Local raw data

The complete local snapshot is stored at:

```text
docs/aireleasetracker/raw/2026-10-20/
```

It contains 424 files (about 9.9 MB):

- 265 model pages in Markdown;
- 11 company pages in Markdown;
- 11 company pages in HTML, retained because they contain the rendered company
  introductions and inline logo symbols;
- 11 extracted SVG company logos;
- 116 individual benchmark pages in Markdown;
- `llms.txt`, `sitemap.xml`, `robots.txt`, the Markdown site index, and four
  supporting HTML pages;
- `manifest.json`, with the source URL, retrieval time, response metadata,
  byte length, and SHA-256 digest for every file.
- `reconciliation.json`, a derived comparison with the current seed catalog:
  24 likely matches, 91 historical gaps, and 150 newer release gaps. This file
  records the pre-import assessment; all 241 gaps were directly imported on
  2026-10-21.

The raw directory is intentionally ignored by Git. The site's terms allow
quoting, citation, and linking with attribution, but ask users not to
republish the complete compiled dataset. Keeping the snapshot local also
matches this project's rule that source snapshots are runtime evidence rather
than committed product data.

## Layout

```text
raw/2026-10-20/
  model/{company}/{model}.md
  company/{company}.md
  company-html/{company}.html
  logos/{company}.svg
  benchmark/{benchmark}.md
  reconciliation.json
  manifest.json
  llms.txt
  sitemap.xml
  robots.txt
  index.md
  latest.html
  analytics.html
  pricing.html
  terms.html
```

The Markdown files are the site's public machine-readable mirrors. The crawl
respected `robots.txt`, did not access `/api/`, account, admin, or paid paths,
and completed with no failed requests.

## Evidence policy

AI Release Tracker is registered as an explicitly labeled third-party source.
Following the direct-import decision on 2026-10-21, all 265 model pages are
written to the catalog: 241 create model versions and 24 enrich existing
versions. The import keeps field evidence and source URLs, assigns `medium`
confidence, and leaves unsupported lifecycle, capability, modality, and exact
API identifier facts unknown. The 89 price tables retain their linked
first-party price-page URL.

Company introductions and logos are also used directly for unambiguous
existing-provider mappings. Ambiguous company-brand mappings remain only in
the raw snapshot.

See [field-assessment.md](field-assessment.md) for the coverage analysis and
recommended data-model changes.
