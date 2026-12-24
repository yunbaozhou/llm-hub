# AI Release Tracker field assessment

## Executive decision

The snapshot was initially assessed as a discovery source. On 2026-10-21 the
import policy was explicitly changed to direct publication with third-party
attribution and `medium` confidence.

The site covers 11 vendors, all of which already exist in LLM Hub. A normalized
name comparison against the current seed catalog found 24 matches, 91
historical gaps, and 150 releases after the existing 2025-05-08 verification
baseline. The direct import added all 241 gaps and enriched the 24 matches.

## Observed coverage

| Source field | Coverage | Current LLM Hub fit | Decision |
| --- | ---: | --- | --- |
| Model name | 265/265 | `ModelVersion.display_name` | Imported directly |
| Developer | 265/265 | `Provider` | Map to existing providers; no new vendors |
| Release date | 265/265 | `ModelVersion.release_date` | Imported with third-party evidence |
| Licensing class | 265/265 | `weight_access`, `license_name` | Imported and normalized |
| Context window | 236/265 | `context_window` | Imported directly |
| Parameter count | 118/265 | `total_parameters`, evidence | 97 scalar values structured; all 118 retained as evidence |
| API pricing | 89/265 | Offering-level temporal pricing | Publish only when an official API code is verified |
| Benchmark results | 164/265, 1,196 rows | Not represented | Keep outside the core MVP catalog |
| Company introduction and logo | 11/11 | Provider metadata and local logo assets | Use directly for unambiguous existing-provider mappings |
| Model editorial summary | 265/265 | `description` | `About` section imported; Q&A omitted |
| Release cadence analytics | Derived | Can be computed from release dates | Do not persist duplicate aggregates |

The 89 pricing pages use four distinct table shapes: input/output only;
input/cached-input/output; input/cached-input/cache-write/output; and a variant
with separate five-minute and one-hour cache-write rates. A pair of flat price
columns would therefore lose material semantics.

## Implemented extensions

### Parameter counts: add to model versions

Parameter counts are stable properties of a concrete model version and improve
catalog filtering and comparison, especially for open-weight models. LLM Hub
now has nullable `total_parameters` and `active_parameters` values using a
64-bit integer representation, connector validation, field evidence, admin
editing, public API fields, and catalog detail rendering. Preserve the source's raw expression in
`FieldEvidence` because mixture-of-experts descriptions may distinguish total
and active parameters or publish only an approximate value.

Do not infer missing counts from model names. Unknown remains `null`.

### Pricing: add below offerings

Pricing belongs to an `Offering` and service channel, not directly to a model
version. The same model can have different rates across providers, regions,
dates, context tiers, batch modes, and cache policies.

The pricing extension now uses this narrow temporal structure:

```text
offering_price_schedule
  offering_id
  currency
  unit_tokens
  effective_from / effective_to
  verified_at
  source_id

offering_price_tier
  schedule_id
  condition_type / condition_value
  input_rate
  cached_input_rate
  cache_write_rate
  cache_write_5m_rate
  cache_write_1h_rate
  output_rate
```

Rates should use fixed-precision decimals, not floating point. Conditions must
remain explicit rather than being embedded in labels such as "over 200K".
Price history must be retained because current price is not a timeless model
fact.

The migration and backward-compatible public response are implemented. Of the
89 tracker price tables, 39 currently resolve to a verified native API
offering and are published. Their linked first-party pricing URL is registered
as the schedule source, while the corresponding model facts retain AI Release
Tracker provenance. The other price tables remain in the raw snapshot until a
provider source confirms the callable API model ID.

## Provider assets and introductions

The snapshot includes all 11 company Markdown pages, rendered HTML pages, and
extracted SVG logo symbols. Eight unambiguous mappings are used directly:
OpenAI, Anthropic, Google, Meta, DeepSeek, Mistral AI, Moonshot AI, and NVIDIA.
Their short Chinese introductions are factual adaptations of the company-page
introductions, and their local SVG assets were refreshed from the tracker.

Qwen, Z.ai, and the tracker's SpaceXSI/xAI naming are retained in the raw
snapshot but do not overwrite Alibaba Cloud, Zhipu AI, or xAI branding because
those mappings are not exact legal or product-name matches.

## Fields that should not expand the core catalog

Benchmark results should not be added to the MVP model-version response. The
product requirements explicitly exclude a model-performance leaderboard, and
benchmark scores are highly dependent on benchmark version, evaluation setup,
reasoning effort, tool access, and reporting party. Adding bare score columns
would create misleading comparisons.

If benchmark exploration becomes a separate product requirement, model it as
independent `Benchmark`, `BenchmarkRun`, and `BenchmarkResult` entities with
test version, split, metric direction, evaluation settings, publisher, source,
and retrieval time. It should be an optional evidence-backed module rather than
fields on `ModelVersion`.

The site's Q&A text and cadence commentary are not imported. The shorter
`About` section is used as the model description under the direct-import
decision and remains attributable to the third-party source.

## Implemented ingestion path

1. Parse all 265 local Markdown model pages deterministically.
2. Resolve providers through the explicit 11-entry map and models by provider,
   external slug, then normalized display name.
3. Create missing model versions with `medium` confidence and a dedicated,
   disabled `third_party_catalog` source.
4. Import release date, context, license, scalar parameter count, and the
   `About` description while retaining raw field evidence.
5. Import all four observed price-table shapes only when the model already has
   one unambiguous, verified native API offering, and preserve the linked
   first-party pricing URL.
6. Leave lifecycle as `unknown` for new versions and do not infer capabilities,
   modalities, active parameters, or fixed API identifiers.

The operation is exposed as the idempotent `llm-hub import-airelease` command.
Verified provider identifiers are maintained separately in
`docs/api-model-codes/official-codes.json` and applied with the idempotent
`llm-hub import-api-codes` command. Release slugs are never used as API model
IDs unless an official provider source explicitly documents the same value.
