# CSS Study Assistant: Architecture and Design

**Status:** Local prototype  
**Document purpose:** Technical overview for engineering review and interviews  
**Scope:** Architecture and behavior discussed and demonstrated during development. This document is based on the development conversation and observed outputs; it is not an independent audit of the repository.

## 1. Executive summary

The CSS Study Assistant is a retrieval-augmented generation (RAG) prototype that answers student questions using the Computational Social Systems curriculum. It combines lexical search over curriculum text with semantic retrieval over embeddings stored in PostgreSQL with the pgvector extension. Reciprocal Rank Fusion (RRF) merges the two ranked result lists; the selected passages and their source metadata are provided to a language model to generate a cited answer.

The prototype was developed and tested locally using Python, FastAPI, Docker Compose, PostgreSQL, pgvector and Azure-hosted model deployments. A successful demonstration imported 100 existing document chunks and returned curriculum answers through the API. The system should be described as a **local prototype**, not a production deployment: access control, gateway quotas, robust data refresh, operational hardening and broader evaluation are future work.

## 2. Problem and design goals

Students need to find rules and requirements in a lengthy curriculum. A keyword-only search can miss relevant passages when a question uses different wording, while a generative model without source evidence can produce unsupported answers. This prototype aims to:

- Retrieve relevant curriculum passages for natural-language questions.
- Combine exact word overlap and semantic similarity.
- Generate a readable response grounded in retrieved passages, with page and source references when available.
- Indicate when the supplied evidence is insufficient.
- Keep document embeddings in a reusable store rather than embedding the entire document for every question.
- Expose the workflow through a simple HTTP API.

The English curriculum used during development is a courtesy translation; the extracted text states that the German version is legally binding. Answers should therefore be treated as assistance with finding information, with the original official source available for verification.

## 3. System context and implemented components

| Component | Current role | Status |
| --- | --- | --- |
| Curriculum PDF | Source of extracted curriculum text and citation metadata | Processed source |
| Python ingestion and JSON | Extracts and chunks source text; persisted embeddings were imported from JSON | Demonstrated for one curriculum |
| Azure embedding deployment | Produces document and question embeddings using `text-embedding-3-small` | Demonstrated; observed dimension 1,536 |
| PostgreSQL and pgvector | Stores chunk text, metadata and embeddings; computes cosine distance for vector retrieval | Local Docker container; demonstrated |
| Keyword retrieval | Python word-token overlap ranking over chunk text loaded from PostgreSQL | Implemented; not BM25 or PostgreSQL full-text search |
| Hybrid fusion | Combines keyword and vector ranks using RRF with constant 60 | Implemented in Python |
| Context builder | Formats retrieved text and citation metadata for the model | Demonstrated |
| Azure language model | Generates an answer using the supplied context | GPT-5-mini deployment demonstrated |
| FastAPI | Exposes a health endpoint and a question endpoint | Demonstrated locally |
| pytest | Covers vector mathematics, ranking, request validation and API behavior | Eight tests reported passing |

### 3.1 Logical architecture

```mermaid
flowchart TD
    PDF[Curriculum PDF] --> INGEST[Extract and chunk]
    INGEST --> EMBED[Document embedding model]
    EMBED --> DB[(PostgreSQL and pgvector)]
    USER[Student] --> API[FastAPI question endpoint]
    API --> QE[Question embedding model]
    API --> KEYWORD[Keyword ranking in Python]
    DB --> KEYWORD
    QE --> VECTOR[pgvector similarity search]
    DB --> VECTOR
    KEYWORD --> FUSION[Reciprocal Rank Fusion]
    VECTOR --> FUSION
    FUSION --> CONTEXT[Context with source metadata]
    CONTEXT --> LLM[Language model]
    LLM --> ANSWER[Answer and citations]
```

Document embedding is an ingestion-time operation. In the demonstrated request flow, each question results in a new question embedding and, when an answer is generated, a language-model request. The LLM does not query the database itself: the application retrieves evidence and supplies it to the model.

## 4. Ingestion and data storage

### 4.1 Observed ingestion flow

1. Extract text and page metadata from the curriculum PDF.
2. Split the extracted text into chunks and keep document ID, page number, chunk number and source URL.
3. Generate an embedding for each chunk using the configured embedding deployment.
4. Store the embedded records in JSON and import them into PostgreSQL.

The demonstrated run created 100 embedded records with 1,536 dimensions and reported 18,541 embedding input tokens. A later import reported 100 new rows and 100 total rows in PostgreSQL. These are observations from this particular dataset and execution, not general performance benchmarks.

Chunking is currently based on extracted text and can split sentences, words, headings or tables. This affects retrieval and answer quality and is a known area for improvement.

### 4.2 PostgreSQL schema

The observed `chunks` table contains:

| Column | Type | Purpose |
| --- | --- | --- |
| `document_id` | `text` | Source document identifier |
| `chunk_number` | `integer` | Chunk identifier within the document |
| `page_number` | `integer` | Page reference from the source PDF |
| `source_url` | `text` | Source document URL |
| `text` | `text` | Extracted passage |
| `embedding_deployment` | `text` | Embedding deployment name used during ingestion |
| `embedding` | `vector(1536)` | Stored chunk embedding |

The composite primary key `(document_id, chunk_number)` identifies chunks. The current schema is tailored to a PDF source: some other formats have no page number or URL and would need a more flexible metadata model.

PostgreSQL runs in a Docker container based on `pgvector/pgvector:0.8.7-pg17-bookworm`. The database port is bound to `127.0.0.1:5432` on the host. A Docker named volume retains database files across ordinary container restarts; it is not a backup. The database password is supplied through environment configuration, not stored in the Compose file. The pgvector extension and table were created manually in the observed setup; automatic first-run initialization was not demonstrated.

The import script uses `ON CONFLICT (document_id, chunk_number) DO NOTHING`: repeat imports skip matching IDs, but **do not update modified content**. This distinction matters for dynamic sources.

## 5. Query and answer workflow

1. A client submits a question to `POST /questions`.
2. The Pydantic request schema strips whitespace and checks question length. The demonstrated configuration uses a minimum of 1 and maximum of 2,000 characters.
3. The application loads chunk text and metadata from PostgreSQL for Python keyword ranking.
4. The configured embedding model converts the question to a vector.
5. The application obtains keyword results in Python and semantic results through pgvector cosine-distance search.
6. RRF merges the ranked lists, and the highest-ranked chunks are selected for context.
7. The context builder includes chunk text, source URL and page number.
8. The language model is instructed to use the supplied evidence, cite sources, treat context as source material and state when it lacks sufficient information.
9. The API returns a JSON answer.

The demonstrated implementation uses five candidates per retrieval branch and keeps up to five fused results. These values are configuration/design choices, not validated universal optima. The keyword path currently loads all chunk text for each request and ranks in Python; this is acceptable for the small prototype but has scaling implications. The data flow shown here reflects the observed code shared during development; it does not assert that retrieval happens in parallel.

### 5.1 Lexical retrieval

The lexical branch tokenizes text, removes a small set of stop words, and ranks chunks according to the number of distinct query words they share with the chunk. This is straightforward and interpretable but has limits: exact word overlap can miss synonyms, different word forms and meaning, while common words or table-of-contents text can produce irrelevant matches. It is not a BM25 implementation.

### 5.2 Semantic and vector retrieval

Semantic retrieval represents both the question and each chunk using embeddings from the same configured embedding model. pgvector compares these vectors using cosine distance (`<=>`); the demonstrated SQL presents similarity as `1 - cosine_distance` [3]. Ranking is based on the smallest distance. In this application, “semantic search” describes the meaning-oriented retrieval goal and “vector search” describes the mechanism; they are one branch, not two independent rankers.

The observed database query filters by `embedding_deployment`. A deployment name alone may not fully identify an embedding model's version or configuration. A production design should record model identity, version, dimensionality, normalization and ingestion version, and ensure the question and indexed documents use compatible embeddings.

### 5.3 Reciprocal Rank Fusion

RRF merges ranked lists without directly adding the lexical overlap score to the cosine similarity score. For each chunk, the implementation adds a contribution from each list in which it appears:

```text
RRF(chunk) = sum over ranked lists: 1 / (k + rank_in_list)
```

Ranks start at 1; a chunk absent from a list contributes zero for that list. Here `k = 60`, a smoothing constant used in the original RRF paper [2]. It is not the number of chunks or requests and should be evaluated rather than assumed optimal.

For example, if a chunk is second in the keyword list and first in the vector list:

```text
keyword contribution = 1 / (60 + 2) = 0.01613
vector contribution  = 1 / (60 + 1) = 0.01639
combined RRF score                    = 0.03252
```

A different chunk that appears only in second position in one list receives approximately `0.01613`. RRF can reward agreement between retrieval methods, but it does not guarantee relevance: candidates missed by both lists cannot be recovered, and rankings and candidate-list sizes affect the result. The RRF score is not a probability that an answer is correct. The implementation uses `(document_id, chunk_number)` to associate rankings with the full source chunk.

## 6. API interface

### Health check

```http
GET /health
```

Example response:

```json
{"state": "ok"}
```

This confirms the endpoint responds; it should not be assumed to verify database or model availability.

### Question endpoint

```http
POST /questions
Content-Type: application/json
```

Example request:

```json
{"question": "What must I complete before registering for the final master's examination?"}
```

The response contains an `answer` string. A blank question was observed to return HTTP 422 through schema validation. An out-of-scope question about cafeteria prices was observed to receive an insufficient-evidence response. Prompted abstention is a model behavior, not a deterministic guarantee.

## 7. Verification and evaluation

### 7.1 Observed checks

- PostgreSQL connectivity and pgvector extension version 0.8.7 were verified locally.
- A JSON import reported 100 inserted chunks and 100 total records.
- For a paraphrased thesis-presentation question, pgvector returned the relevant page 13 passage as the first vector result. Its score was approximately 0.443 and closely matched the earlier Python implementation.
- End-to-end API requests produced an answer about the presentation requirement, an answer about examination registration requirements and an insufficient-evidence response for cafeteria prices.
- Eight pytest tests were reported passing, covering cosine similarity, ranking, schema validation and API endpoint behavior. The successful API test replaces database loading and answer generation with fakes; it is not a live database or model integration test.

### 7.2 What these checks do not prove

The observed examples do not establish overall retrieval quality, complete curriculum coverage, source faithfulness, performance under load or production security. Similarity and RRF scores are not probabilities. PDF extraction artifacts, cutoff chunks and irrelevant passages can affect answers. For out-of-scope questions, the model may cite irrelevant passages or make claims beyond the retrieved evidence.

A stronger evaluation should maintain a versioned set of realistic questions, expected evidence and answerability labels. Compare keyword, vector and hybrid retrieval using measures such as relevant-passage recall at k and rank position; inspect answers for correctness, citation support and appropriate abstention. Include paraphrases, ambiguous questions, questions requiring multiple passages, unsupported questions and content in tables. A larger dataset is needed before concluding that one strategy is consistently better.

## 8. Dynamic and heterogeneous data: proposed extension

The current prototype is based on a static imported curriculum. The following is a design proposal, not functionality demonstrated as implemented.

### 8.1 Source scenarios

| Source or update | Proposed handling |
| --- | --- |
| New file | Detect it, extract text, chunk, embed and index it. |
| Changed file | Detect the version or content change, process the new version and replace obsolete searchable chunks. |
| Deleted file | Detect deletion and remove or deactivate its indexed chunks according to retention policy. |
| Unchanged file | Reuse existing indexed content and embeddings. |
| Frequently changing structured fact | Consider an authorised query against the source of truth at question time. |

A scheduled job could scan a document folder daily. Other scenarios may call for more frequent polling, events or database change-data capture. Every strategy has an update delay and needs a recovery approach for missed changes. Existing source systems' change and deletion detection vary by connector [4].

### 8.2 Format-aware extraction

Use a separate extractor for each supported format and convert output to a common representation. PDFs may need OCR for scanned pages; Word files may provide paragraphs and tables; HTML needs content extraction; spreadsheets and CSV require preserving headers, sheet names and row context. Store appropriate citation metadata per source instead of assuming every source has a PDF page number. Tables should be checked for extraction quality before relying on them for numeric answers.

### 8.3 Incremental indexing design

A document registry could store a stable source ID, source URI, version or last-modified time, content hash, extraction status, indexing timestamp and embedding configuration. For each changed document:

1. Detect a new or changed version through timestamps, hashes, events or source change tracking.
2. Extract and validate the content with the appropriate parser.
3. Produce chunks and embeddings for that version; reuse an embedding only when content and embedding configuration are compatible.
4. Stage the completed version, then switch the searchable version transactionally so an interrupted update does not leave a partial document.
5. Remove or deactivate superseded chunks, including chunks that disappeared when a document became shorter.
6. Record failures and support safe retries; define how deletions, renames and retention are handled.

Document and chunk identities must remain unambiguous across versions. Batch processing should respect API rate limits and costs. A change to the embedding model or chunking strategy can require a reindex even when the source document is unchanged.

### 8.4 Structured databases

Embedding row descriptions can support questions about meaning. Direct, permission-controlled database queries are preferable for facts that must be current, such as live course availability or exact totals. A hybrid application can use both, but must enforce allowed queries and user authorization; retrieval does not grant permission to disclose data.

## 9. Security, operations and production considerations

**Current observations:** secrets were configured through a local `.env` file and PostgreSQL was bound to host loopback. The API validates request text length. These are useful local-development controls, not evidence that a production gateway or identity system exists.

**Before external deployment**, design and implement:

- Authentication and per-user authorization, including source-level permissions in retrieval.
- API gateway request rate limiting, request-size validation and per-user quotas.
- Enforceable per-user and overall cost ceilings; provider budgets or alerts alone are not necessarily hard spending limits.
- Managed secret storage, secret rotation and least-privilege database identities. The local database bootstrap user should not be treated as the final production application identity.
- Timeouts, retries with backoff, error handling, health/readiness checks and observability without exposing credentials or sensitive document contents.
- Backups and tested recovery for PostgreSQL and source data; a Docker volume is persistence, not backup.
- Prompt-injection defenses, output handling and a policy for insufficient evidence. Instructions to the model are one layer, not a complete security boundary.
- A deployment plan, dependency management, migration/initialization automation and repeatable environment setup.

## 10. Repository guide and operational notes

The following paths are based on files discussed during development and should be checked against the repository before publishing:

| Path | Responsibility |
| --- | --- |
| `src/css_assistant/main.py` | FastAPI endpoints |
| `src/css_assistant/schemas.py` | Question request validation |
| `src/css_assistant/run_search.py` | Retrieval, fusion, context and answer orchestration |
| `src/css_assistant/run_embedding.py` | Embedding configuration and client |
| `src/css_assistant/retrieval/keyword_search.py` | Word overlap ranking |
| `src/css_assistant/retrieval/database_search.py` | Database-backed vector retrieval and chunk loading |
| `src/css_assistant/retrieval/hybrid_search.py` | RRF and result reconstruction |
| `src/css_assistant/generation/context.py` | Context formatting |
| `src/css_assistant/generation/llm_config.py` | Model configuration and answer generation |
| `src/css_assistant/import_chunks.py` | Import precomputed JSON records into PostgreSQL |
| `sql/001_create_chunks.sql` | Table creation SQL |
| `tests/` | Unit and API tests |

The observed development environment was Windows PowerShell with a Python virtual environment. Start the Docker database before the API; the extension and schema must exist before importing or searching. The `.env` file must supply the database password and the configured Azure endpoint, API key and deployment settings. Do not commit credentials. Existing Python imports rely on the current launch method and `PYTHONPATH` in some test runs; packaging and consistent imports remain an improvement.

## 11. Suggested next steps

1. Verify and document repeatable local setup, schema initialization, dependency installation and database recovery.
2. Add a small versioned evaluation set and compare retrieval methods across more question types.
3. Improve extraction and chunk boundaries, especially for tables and adjacent paragraphs.
4. Implement incremental ingestion with versioning, safe replacement and deletion handling.
5. Add authentication, gateway enforcement, cost controls and operational monitoring before external use.

## References

1. Lewis, P. et al. (2020). *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*. NeurIPS 2020. https://papers.nips.cc/paper/2020/hash/6b493230205f780e1bc26945df7481e5-Abstract.html
2. Cormack, G. V., Clarke, C. L. A. and Büttcher, S. (2009). *Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods*. SIGIR 2009, pp. 758–759. https://doi.org/10.1145/1571941.1572114 ; [author-hosted paper](https://cormack.uwaterloo.ca/cormack/cormacksigir09-rrf.pdf).
3. pgvector project. *pgvector documentation*: vector distances, cosine similarity and PostgreSQL usage. https://github.com/pgvector/pgvector
4. Microsoft Learn. *Define index projections*: change tracking, incremental chunk updates and deletion considerations. https://learn.microsoft.com/azure/search/index-projections-concept-intro
5. Microsoft Learn. *Relevance scoring in hybrid search using Reciprocal Rank Fusion*. https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking
6. University of Graz. *Curriculum for the Master's Degree Programme Computational Social Systems*, English courtesy translation, version effective 1 October 2025. https://static.uni-graz.at/fileadmin/_files/_faculty_sites/_sowi/Studienservice/Masterpruefung/CSS/MA_Computational_Social_Systems_Beschluss_Senat_KFU_25062025_TU_23062025_eng-GB_BW.pdf
