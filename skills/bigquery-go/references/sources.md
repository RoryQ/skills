# Upstream Sources & Verification Metadata

> **Offline-First Note**: All actionable rules are bundled in `references/*.md`.
> Agents running behind corporate firewalls must **not** attempt to fetch these
> URLs at runtime. Use these links as authoritative citations in PR reviews and
> as the source list when refreshing this skill.

- **Last Verified**: `2026-11-28`
- **Target Go Clients**: `cloud.google.com/go/bigquery`, `cloud.google.com/go/bigquery/storage/managedwriter`, `cloud.google.com/go/bigquery/storage/apiv1`
- **Dialect**: GoogleSQL

## Release Feeds & Changelogs (Local Drift Checks)

| Source | URL | What to Watch |
| :--- | :--- | :--- |
| BigQuery Release Notes (Atom feed) | https://cloud.google.com/feeds/bigquery-release-notes.xml | New SQL/DDL features, storage billing, limits, deprecations |
| BigQuery Release Notes (Web) | https://cloud.google.com/bigquery/docs/release-notes | Human-readable release notes |
| Go Client Releases (`google-cloud-go`) | https://github.com/googleapis/google-cloud-go/releases | `bigquery/v*` releases, `managedwriter` updates, deprecations |
| Go Client Changelog (`CHANGES.md`) | https://github.com/googleapis/google-cloud-go/blob/main/bigquery/CHANGES.md | Detailed Go client API changes |
| Go Client Reference (`pkg.go.dev`) | https://pkg.go.dev/cloud.google.com/go/bigquery | Go API signatures & doc comments |

## Documentation Mapping

### Schema & Storage ([schema-and-storage.md](./schema-and-storage.md))
- Partitioned tables: https://cloud.google.com/bigquery/docs/partitioned-tables
- Clustered tables: https://cloud.google.com/bigquery/docs/clustered-tables
- Nested and repeated columns (`STRUCT`/`ARRAY`): https://cloud.google.com/bigquery/docs/nested-repeated
- Storage optimization & billing models: https://cloud.google.com/bigquery/docs/best-practices-storage

### Queries & Cost Control ([queries-and-cost.md](./queries-and-cost.md))
- Query computation best practices: https://cloud.google.com/bigquery/docs/best-practices-performance-compute
- Controlling costs in BigQuery: https://cloud.google.com/bigquery/docs/best-practices-costs
- Querying partitioned tables (pruning): https://cloud.google.com/bigquery/docs/querying-partitioned-tables
- DML best practices (`MERGE`, batching): https://cloud.google.com/bigquery/docs/data-manipulation-language#best_practices

### Ingestion & Go Client ([ingestion-and-go-client.md](./ingestion-and-go-client.md))
- Storage Write API overview & best practices: https://cloud.google.com/bigquery/docs/write-api-best-practices
- Go `managedwriter` package: https://pkg.go.dev/cloud.google.com/go/bigquery/storage/managedwriter
- Storage Read API: https://cloud.google.com/bigquery/docs/reference/storage
- Batch loading data from Cloud Storage: https://cloud.google.com/bigquery/docs/loading-data-cloud-storage
- Go client library reference: https://cloud.google.com/bigquery/docs/reference/libraries#client-libraries-install-go

### Materialized Views & BigLake ([materialized-views-and-biglake.md](./materialized-views-and-biglake.md))
- Materialized views overview: https://cloud.google.com/bigquery/docs/materialized-views-intro
- BigLake tables for Apache Iceberg: https://cloud.google.com/bigquery/docs/iceberg-tables

### Search, Vector & BQML ([search-vector-and-bqml.md](./search-vector-and-bqml.md))
- Search indexes: https://cloud.google.com/bigquery/docs/search-intro
- Vector search: https://cloud.google.com/bigquery/docs/vector-search-intro
- BigQuery ML & AI functions: https://cloud.google.com/bigquery/docs/bqml-introduction

## Refresh Checklist

When updating this skill after new upstream releases:
1. Run `python3 skills/bigquery-go/scripts/check_updates.py` from a network-enabled machine.
2. Review relevant Google Cloud doc pages and `bigquery/CHANGES.md` for changed defaults, new best practices, or deprecations.
3. Update the affected `references/*.md` files (and `SKILL.md` if any top-level rule or decision table changes).
4. Bump `Last Verified` in this file to today's date (`YYYY-MM-DD`).
