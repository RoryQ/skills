# Search Indexes, Vector Search & BQML / AI Functions

Load this guide only when a task or PR explicitly uses BigQuery Search Indexes, Vector Search, or BigQuery ML / AI functions.

## 1. Full-Text Search Indexes

Use `CREATE SEARCH INDEX` when you need fast point lookups or substring/token search inside unstructured `STRING` or `JSON` columns (e.g., log search, event lookup):

```sql
CREATE SEARCH INDEX LogsSearchIdx
ON analytics.AppLogs (Message, Payload);
```

- Query with `SEARCH(table, 'search_terms')` or `SEARCH(column, 'terms')` so BigQuery uses the search index.
- Only index columns that are actually searched (avoid indexing `ALL COLUMNS` on wide tables unless required — it increases storage and index maintenance cost).
- Check `INFORMATION_SCHEMA.SEARCH_INDEXES` to verify index coverage (`coverage_percentage`) is complete before relying on it for latency SLAs.

## 2. Vector Search (`VECTOR_SEARCH` & `CREATE VECTOR INDEX`)

Use BigQuery Vector Search for large-scale similarity search (RAG, recommendations, semantic clustering) over `ARRAY<FLOAT64>` embedding columns:

```sql
CREATE VECTOR INDEX DocsEmbeddingIdx
ON analytics.Documents (Embedding)
OPTIONS (
  index_type = 'IVF',
  distance_type = 'COSINE'
);
```

### Best Practices
- **Pre-filtering vs. Post-filtering**:
  - **Pre-filters** (on columns stored in the vector index via `STORING (...)`) prune the search space *before* finding nearest neighbors — much faster and preserves Top-K recall.
  - **Post-filters** (applied outside the index after `VECTOR_SEARCH`) can return fewer than `top_k` rows or miss relevant matches if the filter is selective.
- **Tune `fraction_lists_to_search`**: Lower values reduce latency and slot cost; higher values improve recall. Benchmark on representative queries rather than guessing.
- **Use exact search (`use_brute_force => true`)** for small tables (< tens of thousands of rows) where maintaining a vector index isn't justified.

## 3. BQML & AI Functions (`AI.PREDICT`, `ML.GENERATE_EMBEDDING`)

- **Bound input row counts before calling remote/LLM models**: Always filter and test with a small `LIMIT` / staging table before running `AI.PREDICT` or `ML.GENERATE_EMBEDDING` across millions of rows — remote model calls incur both BigQuery and Vertex AI API costs/quotas.
- **Persist generated embeddings**: Write embeddings to a partitioned table incrementally (only for new/changed rows) rather than recomputing them at query time.
- **Handle remote call failures gracefully**: Inspect `ml_generate_embedding_status` / remote status columns returned by batch AI functions so partial Vertex AI quota errors don't silently drop rows.
