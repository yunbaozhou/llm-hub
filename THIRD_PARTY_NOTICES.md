# Third-party notices

The MIT license in `LICENSE` applies to original LLM Hub source code and
documentation unless a file states otherwise. It does not grant rights to
third-party content bundled with, referenced by, or collected by the project.

## Provider logos

The catalog includes assets from the LiteLLM UI bundle, official provider
favicons, and AI Release Tracker. The
[asset inventory](src/llm_hub/static/provider-logos/README.md) records sources
and retrieval dates. Provider names, logos, and other brand elements
remain the property of their respective owners and may be subject to separate
trademark or asset licenses.

## Fonts

The web interface bundles the Latin subset of Source Serif 4
(`src/llm_hub/static/fonts/`), taken from `@fontsource-variable/source-serif-4`
5.3.2 and licensed under the SIL Open Font License 1.1. The license text is
kept beside the font file.

## Catalog evidence and snapshots

Catalog records may link to official provider pages and other source material.
Source pages, response snapshots, excerpts, and factual data remain subject to
the terms and rights of their respective providers. Raw source snapshots are
kept out of this repository by design. See the
[AI Release Tracker import notes](docs/aireleasetracker/README.md) and
[catalog audit](docs/data-completeness/README.md) for provenance, including
references to models.dev, OpenRouter and LiteLLM. The curated flagship profiles
under `src/llm_hub/data/flagships/` paraphrase the provider pages they cite and
record published benchmark scores with a link to whoever reported them; see
[the data guide](docs/flagship-data.md).

When adding an asset or source excerpt, contributors must record its origin,
license or terms when known, and any required attribution. Do not add content
that cannot be redistributed under a clear license or permission.
