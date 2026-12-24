# Official API model codes

`official-codes.json` maps catalog release records to model identifiers that are
explicitly documented by the provider for its native API. A release page slug is
not an API model identifier and must not be added to this file by convention or
name inference.

The source pages fetched on 2026-10-21 are retained under the ignored
`raw/2026-10-21/` snapshot directory. Apply the verified records with:

```console
uv run llm-hub import-api-codes docs/api-model-codes/official-codes.json
```
