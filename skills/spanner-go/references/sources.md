# Upstream Sources & Verification Metadata

> **Offline-First Note**: All actionable rules are bundled in `references/*.md`.
> Agents running behind corporate firewalls must **not** attempt to fetch these
> URLs at runtime. Use these links as authoritative citations in PR reviews and
> as the source list when refreshing this skill.

- **Last Verified**: `2026-11-28`
- **Target Go Client**: `cloud.google.com/go/spanner` (v1.x, multiplexed sessions enabled by default)
- **Dialect**: GoogleSQL

## Release Feeds & Changelogs (Automated Drift Checks)

| Source | URL | What to Watch |
| :--- | :--- | :--- |
| Cloud Spanner Release Notes (Atom feed) | https://cloud.google.com/feeds/spanner-release-notes.xml | New DDL features, query optimizer changes, limits, deprecations |
| Cloud Spanner Release Notes (Web) | https://cloud.google.com/spanner/docs/release-notes | Human-readable release notes |
| Go Client Releases (`google-cloud-go`) | https://github.com/googleapis/google-cloud-go/releases | `spanner/v*` releases, new options, default behavior changes |
| Go Client Changelog (`CHANGES.md`) | https://github.com/googleapis/google-cloud-go/blob/main/spanner/CHANGES.md | Detailed Go client API changes |
| Go Client Reference (`pkg.go.dev`) | https://pkg.go.dev/cloud.google.com/go/spanner | Go API signatures & doc comments |

## Documentation Mapping

### Schema & Migrations ([schema-and-migrations.md](./schema-and-migrations.md))
- Schema design best practices: https://cloud.google.com/spanner/docs/schema-design
- Schema and data model (interleaving, keys): https://cloud.google.com/spanner/docs/schema-and-data-model
- Secondary indexes: https://cloud.google.com/spanner/docs/secondary-indexes
- Row deletion policies (TTL): https://cloud.google.com/spanner/docs/ttl/overview
- Online schema updates (DDL): https://cloud.google.com/spanner/docs/schema-updates
- Bit-reversed positive sequences: https://cloud.google.com/spanner/docs/reference/standard-sql/data-definition-language#sequence_statements

### Transactions & Writes ([transactions-and-writes.md](./transactions-and-writes.md))
- Transactions overview: https://cloud.google.com/spanner/docs/transactions
- Timestamp bounds & stale reads: https://cloud.google.com/spanner/docs/timestamp-bounds
- DML vs. Mutations: https://cloud.google.com/spanner/docs/dml-versus-mutations
- Partitioned DML: https://cloud.google.com/spanner/docs/dml-partitioned
- Lock contention & troubleshooting aborts: https://cloud.google.com/spanner/docs/introspection/lock-statistics
- Quotas & limits (80k mutations / 100 MB): https://cloud.google.com/spanner/quotas

### Queries, Go Client & Emulator ([queries-and-go-client.md](./queries-and-go-client.md))
- SQL best practices: https://cloud.google.com/spanner/docs/sql-best-practices
- Query execution plans: https://cloud.google.com/spanner/docs/query-execution-plans
- Go client library guide: https://cloud.google.com/spanner/docs/reference/libraries#client-libraries-install-go
- Sessions & multiplexed sessions: https://cloud.google.com/spanner/docs/sessions
- Spanner Emulator overview & limitations: https://cloud.google.com/spanner/docs/emulator

### Spanner Queues ([queues.md](./queues.md))
- Spanner queues overview: https://cloud.google.com/spanner/docs/queues-overview
- Use Spanner queues: https://cloud.google.com/spanner/docs/queues-use
- Spanner queues scenarios & examples: https://cloud.google.com/spanner/docs/queues-scenarios
- Fine-grained access control for queues: https://cloud.google.com/spanner/docs/queues-access-control

### Spanner Graph ([graph.md](./graph.md))
- Spanner Graph overview: https://cloud.google.com/spanner/docs/graph/overview
- Spanner Graph schema design: https://cloud.google.com/spanner/docs/graph/schema-overview
- GQL query patterns & best practices: https://cloud.google.com/spanner/docs/graph/queries-overview

### Change Streams ([change-streams.md](./change-streams.md))
- Change streams overview: https://cloud.google.com/spanner/docs/change-streams
- Manage change streams (DDL, retention, capture types): https://cloud.google.com/spanner/docs/change-streams/manage
- Build change stream readers (Dataflow & API): https://cloud.google.com/spanner/docs/change-streams/use-dataflow

### Full-Text, Vector & Hybrid Search ([search-and-vector.md](./search-and-vector.md))
- Full-text search overview: https://cloud.google.com/spanner/docs/full-text-search/overview
- Vector search (KNN & ANN): https://cloud.google.com/spanner/docs/find-approximate-nearest-neighbors
- Hybrid search patterns: https://cloud.google.com/spanner/docs/full-text-search/hybrid-search

### Observability, BatchWrite, Directed Reads, Proto & FGAC
- Request & transaction tags: https://cloud.google.com/spanner/docs/introspection/troubleshooting-with-tags
- Request priorities: https://cloud.google.com/spanner/docs/request-priorities
- Directed reads: https://cloud.google.com/spanner/docs/directed-reads
- BatchWrite API: https://cloud.google.com/spanner/docs/dml-versus-mutations#batch-write
- Isolation levels (Serializable & Repeatable Read): https://cloud.google.com/spanner/docs/isolation-levels
- Foreign keys: https://cloud.google.com/spanner/docs/foreign-keys/overview
- Proto bundles: https://cloud.google.com/spanner/docs/reference/standard-sql/protocol-buffers
- Fine-grained access control: https://cloud.google.com/spanner/docs/fgac-about
- Geo-partitioning: https://cloud.google.com/spanner/docs/geo-partitioning

## Refresh Checklist

When updating this skill after new upstream releases:
1. Run `python3 skills/spanner-go/scripts/check_updates.py` from a network-enabled machine.
2. Review relevant Google Cloud doc pages and `spanner/CHANGES.md` for changed defaults, new best practices, or deprecations.
3. Update the affected `references/*.md` files (and `SKILL.md` if any top-level rule or decision table changes).
4. Bump `Last Verified` in this file to today's date (`YYYY-MM-DD`).
