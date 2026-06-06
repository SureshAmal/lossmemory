# Lossmemory API Documentation

This document describes the implemented Lossmemory API: how requests flow through the service, what each endpoint does, and how memory is stored, extracted, embedded, traced, and retrieved.

## Base URL

```text
/api/v1
```

OpenAPI is available at:

```text
/api/schema/
/api/docs/
```

## Response Envelope

All successful API responses use the same envelope:

```json
{
  "success": true,
  "data": {}
}
```

When `include_meta=true`, the response also includes trace and usage metadata:

```json
{
  "success": true,
  "data": {},
  "meta": {
    "request_id": "req_...",
    "trace_id": "trace_...",
    "operation": "memory.retrieve",
    "usage": {},
    "models": {}
  }
}
```

## Implemented Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/memory/retrieve` | Retrieve relevant memory for a query |
| `POST` | `/api/v1/memory/events` | Store raw events and optionally extract memories |
| `POST` | `/api/v1/memory/files` | Upload files, chunk text, embed chunks, and optionally extract memories |
| `POST` | `/api/v1/memories/` | Create a memory directly |
| `GET` | `/api/v1/memories/` | List memories |
| `GET` | `/api/v1/memories/{id}/` | Read one memory |
| `PATCH` | `/api/v1/memories/{id}/` | Update one memory |
| `DELETE` | `/api/v1/memories/{id}/` | Soft-delete one memory |

## Core Concepts

### Project

`project` is the primary namespace. Every event, memory, file, chunk, relation, and trace belongs to one project.

Example:

```json
{
  "project": "businessight"
}
```

### Session

`session` is optional. When provided, memory defaults to session-scoped behavior.

Default retrieval behavior:

| Request Shape | Retrieval Scope |
|---|---|
| `project` only | project memory |
| `project + session` | session memory only |
| `project + session + include_project_memory=true` | session memory plus project memory |
| `project + user_id + include_user_memory=true` | user memory is included if present |

### Memory Scopes

Supported scopes:

```text
session
project
user
global
temporary
```

### Memory Types

Supported types:

```text
semantic
episodic
procedural
summary
document_chunk
rule
```

## Request Flow Overview

```text
Client
  |
  v
DRF view
  |
  v
Serializer validation
  |
  v
Service layer
  |
  v
Repository layer
  |
  v
PostgreSQL + pgvector
```

Views are intentionally thin. They validate input, call a service, and return a standard response envelope.

Business logic lives in services:

- `RetrievalService`
- `MemoryWriteService`
- `MemoryExtractionService`
- `FileIngestionService`
- `EmbeddingService`
- `TracingService`

Database access lives in repositories:

- `ProjectRepository`
- `EventRepository`
- `MemoryRepository`
- `TraceRepository`

## Retrieve Memory

### Endpoint

```http
POST /api/v1/memory/retrieve
```

Use this endpoint before calling the main LLM. It returns relevant memories and a prompt-ready `context` string.

### Request

```json
{
  "project": "businessight",
  "session": "session-123",
  "query": "what did we decide about raw SQL output?",
  "include_project_memory": false,
  "include_user_memory": false,
  "types": ["semantic", "episodic", "procedural", "summary"],
  "limit": 8,
  "min_score": 0.65,
  "context_format": "bullet",
  "include_raw": true,
  "include_meta": true
}
```

### Important Fields

| Field | Required | Description |
|---|---:|---|
| `project` | Yes | Project namespace |
| `query` | Yes | Query used for retrieval |
| `session` | No | Session/thread identifier |
| `include_project_memory` | No | Include project memory with session memory |
| `include_user_memory` | No | Include user-level memory |
| `types` | No | Filter memory types |
| `limit` | No | Max returned memories |
| `min_score` | No | Minimum vector similarity score |
| `include_raw` | No | Include raw memory objects |
| `include_meta` | No | Include trace and usage metadata |

### Response

```json
{
  "success": true,
  "data": {
    "scope": "session",
    "project": "businessight",
    "session": "session-123",
    "context": "- The analytics API should return structured output.",
    "memories": [
      {
        "id": "12469ec0-c66e-4cf5-aaa9-04a276b501ea",
        "type": "procedural",
        "scope": "session",
        "content": "The analytics API should return structured output.",
        "score": 0.91,
        "importance_score": 0.65,
        "confidence_score": 0.7,
        "created_at": "2026-06-05T03:32:20.142762+00:00",
        "updated_at": "2026-06-05T03:32:20.142771+00:00"
      }
    ]
  },
  "meta": {
    "request_id": "req_...",
    "trace_id": "trace_...",
    "operation": "memory.retrieve",
    "project": "businessight",
    "session": "session-123",
    "scope": "session",
    "usage": {
      "total_tokens": 7,
      "input_tokens": 7,
      "output_tokens": 0,
      "embedding_tokens": 7,
      "estimated": true
    },
    "models": {
      "embedding_model": "gemini-embedding-002",
      "embedding_dimensions": 768
    },
    "retrieval": {
      "strategy": "vector_hybrid_ready",
      "limit": 8,
      "returned": 1,
      "min_score": 0.65,
      "reranked": false
    }
  }
}
```

### Internal Flow

```text
POST /memory/retrieve
  |
  |-- Validate request
  |-- Get or create project
  |-- Get or create session if session is provided
  |-- Embed query
  |-- Build scope filters
  |-- Search pgvector using cosine distance
  |-- If vector search returns nothing, use keyword fallback
  |-- Build prompt-ready context
  |-- Persist TraceRecord
  |-- Send Langfuse observation if configured
  |-- Return data and optional meta
```

## Store Events and Extract Memory

### Endpoint

```http
POST /api/v1/memory/events
```

Use this endpoint after a chat turn, tool result, system event, or API event.

The endpoint always stores raw events. It can also extract durable memory from those events.

### Request

```json
{
  "project": "businessight",
  "session": "session-123",
  "source": "chat",
  "messages": [
    {
      "role": "user",
      "content": "The project should use service classes for memory workflows."
    }
  ],
  "memory_write": {
    "mode": "sync",
    "extract": true,
    "target_scope": "session",
    "allowed_types": ["semantic", "episodic", "procedural"]
  },
  "include_meta": true
}
```

### `memory_write.mode`

| Mode | Behavior |
|---|---|
| `none` | Store raw events only |
| `sync` | Store events and extract memories in the request |
| `background` | Store events and enqueue Celery extraction |

If background queueing fails, the service falls back to sync extraction so extraction is not silently skipped.

### Response

```json
{
  "success": true,
  "data": {
    "event_id": "8658844e-5679-43c2-b894-33072b093046",
    "stored_messages": 1,
    "memory_write": {
      "mode": "sync",
      "status": "completed",
      "job_id": null,
      "memories_extracted": 1,
      "memory_ids": ["12469ec0-c66e-4cf5-aaa9-04a276b501ea"],
      "embedding_tokens": 9
    }
  },
  "meta": {
    "request_id": "req_...",
    "trace_id": "trace_...",
    "operation": "memory.write",
    "usage": {
      "total_tokens": 16,
      "input_tokens": 16,
      "output_tokens": 0,
      "embedding_tokens": 9,
      "estimated": true
    },
    "models": {
      "embedding_model": "gemini-embedding-002",
      "extraction_model": "gemini-2.5-flash"
    }
  }
}
```

### Internal Flow

```text
POST /memory/events
  |
  |-- Validate request
  |-- Get or create project
  |-- Get or create session
  |-- Store raw MemoryEvent rows
  |-- If extract=false or mode=none, stop
  |-- Extract candidate memories
  |     |-- Use Gemini when GOOGLE_API_KEY is configured
  |     |-- Otherwise use deterministic local extractor
  |-- Filter low-value or sensitive candidates
  |-- Deduplicate by normalized content
  |-- Embed each accepted memory
  |-- Store MemoryItem rows
  |-- Persist TraceRecord
  |-- Send Langfuse observation if configured
  |-- Return event and extraction result
```

### Sensitive Content Handling

Generated memories are rejected if they look like they contain:

- API keys
- passwords
- private keys
- secrets
- access tokens
- refresh tokens
- payment data

Raw events are still stored. The filtering applies to generated long-term memories.

## Upload Files

### Endpoint

```http
POST /api/v1/memory/files
Content-Type: multipart/form-data
```

Use this endpoint to upload text-like files, create embedded chunks, and optionally extract durable memories from the file content.

### Multipart Fields

| Field | Required | Description |
|---|---:|---|
| `payload` | Yes | JSON string containing project, scope, chunking, and extraction options |
| `files` | Yes | One or more uploaded files |

### Payload

```json
{
  "project": "businessight",
  "session": "session-123",
  "scope": "session",
  "store_file": true,
  "extract_memories": true,
  "chunking": {
    "chunk_size": 1000,
    "chunk_overlap": 150
  },
  "include_meta": true
}
```

### Request Example

```bash
curl -X POST http://127.0.0.1:8000/api/v1/memory/files \
  -F 'payload={
    "project": "businessight",
    "session": "session-123",
    "scope": "session",
    "store_file": true,
    "extract_memories": true,
    "chunking": {
      "chunk_size": 1000,
      "chunk_overlap": 150
    },
    "include_meta": true
  }' \
  -F 'files=@README.md;type=text/markdown'
```

### Response

```json
{
  "success": true,
  "data": {
    "files": [
      {
        "id": "670fcf0e-5cd2-4e5d-a311-2bd81069fcbc",
        "name": "notes.md",
        "mime_type": "text/markdown",
        "scope": "session",
        "status": "processed",
        "checksum": "sha256:...",
        "stored": true,
        "chunks_created": 2,
        "memories_extracted": 1,
        "memory_ids": ["56d95e32-7ac1-4cea-93b9-f37bcdecc2ed"],
        "embedding_tokens": 23
      }
    ]
  },
  "meta": {
    "request_id": "req_...",
    "trace_id": "trace_...",
    "operation": "memory.file_ingest",
    "usage": {
      "total_tokens": 23,
      "input_tokens": 23,
      "output_tokens": 0,
      "embedding_tokens": 23,
      "estimated": true
    },
    "models": {
      "embedding_model": "gemini-embedding-002",
      "embedding_dimensions": 768
    }
  }
}
```

### Internal Flow

```text
POST /memory/files
  |
  |-- Validate payload
  |-- Get or create project
  |-- Get or create session
  |-- Compute SHA-256 checksum
  |-- Store uploaded file under MEDIA_ROOT/memory_files when store_file=true
  |-- Extract UTF-8 text
  |-- Chunk text using chunk_size and chunk_overlap
  |-- Embed each chunk
  |-- Store FileChunk rows
  |-- If extract_memories=true, extract durable memories from file text
  |-- Persist TraceRecord
  |-- Send Langfuse observation if configured
  |-- Return file processing result
```

### Current File Format Support

Current implementation supports UTF-8 text-like files. Examples:

- `.txt`
- `.md`
- `.json`
- `.csv`
- source code files

PDF, DOCX, images, and binary files need dedicated extractors before production use.

## Direct Memory CRUD

### Create Memory

```http
POST /api/v1/memories/
```

```json
{
  "project": "businessight",
  "session": null,
  "scope": "project",
  "type": "procedural",
  "content": "Use services and repositories for memory workflows.",
  "importance_score": 0.9,
  "confidence_score": 1.0,
  "embed": true,
  "include_meta": true
}
```

### List Memories

```http
GET /api/v1/memories/?project=businessight&session=session-123&type=procedural&limit=20&include_meta=true
```

### Read Memory

```http
GET /api/v1/memories/{id}/
```

### Update Memory

```http
PATCH /api/v1/memories/{id}/
```

```json
{
  "content": "Use service classes for memory workflows.",
  "importance_score": 0.95,
  "confidence_score": 1.0,
  "reembed": true,
  "include_meta": true
}
```

### Delete Memory

```http
DELETE /api/v1/memories/{id}/
```

This performs a soft delete by setting `deleted_at`.

```json
{
  "reason": "outdated",
  "include_meta": true
}
```

## Tracing Flow

Lossmemory records traces in two places:

1. Local `TraceRecord` database rows.
2. Langfuse observations when Langfuse environment variables are configured.

Supported traced operations:

```text
memory.retrieve
memory.write
memory.file_ingest
```

Trace metadata includes:

- request ID
- trace ID
- operation
- project
- session
- latency
- estimated token usage
- model names
- retrieval stats when applicable

## Embedding Flow

```text
Text
  |
  v
EmbeddingService
  |
  |-- If GOOGLE_API_KEY is configured:
  |     use Gemini embedding API
  |
  |-- Otherwise:
  |     use deterministic local embedding fallback
  |
  v
vector(768)
  |
  v
PostgreSQL + pgvector
```

Default embedding model:

```text
gemini-embedding-002
```

Default embedding dimensions:

```text
768
```

## Retrieval Storage

Memories are stored in `memory_memoryitem`.

File chunks are stored in `memory_filechunk`.

Both use pgvector:

```text
embedding vector(768)
```

The migrations create HNSW cosine indexes:

```text
memory_embedding_hnsw_idx
file_chunk_embedding_hnsw_idx
```

## Background Jobs

Celery tasks:

```text
extract_memories
embed_file_chunks
```

Run worker:

```bash
uv run celery -A config worker -l info
```

## Known Limitations

- Conflict and supersession logic is not implemented yet.
- Zep-style entity graph extraction is not implemented yet.
- File extraction is currently UTF-8 text based.
- There is no authentication layer by design at this stage.
- Formal pytest coverage is still pending.

## Recommended Client Flow

For a chat or agent application:

```text
1. Before LLM call:
   POST /memory/retrieve

2. Inject returned data.context into the LLM prompt.

3. After user/assistant/tool turn:
   POST /memory/events

4. If files are uploaded:
   POST /memory/files

5. For explicit user rules or durable facts:
   POST /memories/
```

This keeps retrieval fast and writes structured without forcing every raw message into long-term memory.
