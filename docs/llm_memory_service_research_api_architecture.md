# LLM Memory Service: Research, API Design, and Architecture

**Version:** 1.0  
**Date:** 2026-06-04  
**Target stack:** Django REST Framework or FastAPI, PostgreSQL, pgvector, Google Gemini Embeddings, Langfuse/OpenTelemetry tracing  
**Primary goal:** Build a reusable memory microservice that can be called by any LLM application, agent, or chat service.

---

## 1. Executive Summary

This document defines a production-ready API architecture for an **LLM memory service**. The service accepts a user query, project identifier, optional session identifier, and optional files. It returns relevant memory for the current request.

The memory service should support:

- **Short-term memory**: session/thread-scoped memory.
- **Long-term memory**: project/user/global memory reused across sessions.
- **Semantic memory**: stable facts and preferences.
- **Episodic memory**: historical events and decisions.
- **Procedural memory**: rules, workflows, coding standards, project instructions.
- **File memory**: uploaded documents, summaries, chunks, and extracted knowledge.
- **Tracing and metadata**: token usage, model names, latency, retrieval stats, and cost when `include_meta` is enabled.

The recommended MVP architecture is:

```text
Client / Agent / LLM App
        |
        | POST /api/v1/memory/retrieve
        v
Memory Service API
        |
        |-- Validate project/session/user
        |-- Embed query using Google Gemini Embeddings
        |-- Search pgvector with metadata filters
        |-- Optional rerank / compact context
        |-- Return memories + prompt-ready context
        |
        v
Main LLM Application
        |
        | POST /api/v1/memory/events
        v
Memory Write Pipeline
        |
        |-- Store raw event
        |-- Extract memory candidates
        |-- Classify semantic/episodic/procedural
        |-- Deduplicate / conflict check
        |-- Embed
        |-- Store
        |-- Trace
```

---

## 2. Research Summary

### 2.1 Memory is usually external state, not model-weight learning

Modern LLM agents generally do not update model weights to remember project information. They use external memory systems: files, vector stores, database rows, summaries, rule files, and context injection.

The standard pattern is:

```text
Past chats / files / actions / corrections
        ↓
Memory extraction / summarization
        ↓
Memory store
        ↓
Retriever
        ↓
Relevant memory injected into prompt
        ↓
LLM response
```

### 2.2 Short-term and long-term memory

LangGraph separates **short-term memory** and **long-term memory**. Short-term memory is thread-scoped, while long-term memory persists across conversations or sessions through custom namespaces. This matches the requirement that if `session` is provided, the service should return session-scoped memory only by default.  
Reference: LangGraph memory documentation: https://docs.langchain.com/oss/python/concepts/memory

### 2.3 Semantic, episodic, and procedural memory

Agent memory is commonly divided into:

| Memory Type | Meaning | Example |
|---|---|---|
| Semantic | Stable facts | “Project uses Django DRF and PostgreSQL.” |
| Episodic | Past events/decisions | “On 2026-06-04, user decided raw output should use a separate API.” |
| Procedural | Rules/workflows | “Use service/factory architecture for this project.” |

This division is useful because each memory type has different retrieval and lifecycle behavior.

### 2.4 Codex-style memory

Codex uses several memory/context mechanisms:

1. **Current task context**: active conversation, repo files, diffs, terminal outputs, and tool results.
2. **AGENTS.md**: manual project instructions loaded before work.
3. **Generated memories**: optional memory generated from previous eligible threads.

Codex documentation emphasizes that required team guidance should remain in `AGENTS.md` or checked-in documentation, while generated memories should be treated as helpful recall, not the only source of truth.  
References:  
- Codex memories: https://developers.openai.com/codex/memories  
- AGENTS.md guide: https://developers.openai.com/codex/guides/agents-md

### 2.5 Claude Code-style memory

Claude Code uses manual memory files such as `CLAUDE.md` and auto memory. Auto memory can store build commands, debugging insights, architecture notes, style preferences, and workflow habits. This supports a useful architectural lesson: separate **manual rules** from **auto-generated memories**.  
Reference: Claude Code memory documentation: https://code.claude.com/docs/en/memory

### 2.6 Windsurf/Cascade-style memory

Cascade separates automatically generated **Memories** from manually defined **Rules** at global/workspace/system levels. This reinforces the same design principle: use generated memories for recall, but use rules for stable behavior.  
Reference: Windsurf Cascade memories: https://docs.windsurf.com/windsurf/cascade/memories

### 2.7 Zep-style temporal memory

Zep uses a temporal knowledge graph. It tracks entities, facts, relationships, and validity over time. This is more advanced than MVP vector memory, but it introduces an important concept: **do not overwrite history blindly**. A new memory should be able to supersede an older memory while preserving the old record.  
References:  
- Zep concepts: https://help.getzep.com/concepts  
- Zep paper: https://arxiv.org/abs/2501.13956

### 2.8 Google embeddings

Google Gemini Embeddings are designed for semantic search, retrieval, classification, clustering, and recommendation use cases. Gemini embedding models support configurable output dimensionality, which allows lower storage and faster vector search when using smaller dimensions.  
References:  
- Gemini Embeddings guide: https://ai.google.dev/gemini-api/docs/embeddings  
- Gemini Embedding 2: https://ai.google.dev/gemini-api/docs/models/gemini-embedding-2

Recommended initial setup:

```text
Embedding provider: Google Gemini API
Embedding model: gemini-embedding-2
Dimensions: 768
Distance metric: cosine
Vector database: PostgreSQL + pgvector
```

### 2.9 pgvector

pgvector allows PostgreSQL to store and search vectors directly. It supports vector similarity search and approximate nearest-neighbor indexes such as HNSW. This is a good fit because memory retrieval needs both vector similarity and normal filters such as `project_id`, `session_id`, `scope`, `type`, and `created_at`.  
Reference: pgvector: https://github.com/pgvector/pgvector

### 2.10 Langfuse and OpenTelemetry

Langfuse supports tracing LLM applications, grouping traces by session, tracking token usage, latency, costs, generation calls, and embedding calls. OpenTelemetry GenAI semantic conventions provide a vendor-neutral schema for tracing generative AI systems.  
References:  
- Langfuse observability overview: https://langfuse.com/docs/observability/overview  
- Langfuse token and cost tracking: https://langfuse.com/docs/observability/features/token-and-cost-tracking  
- OpenTelemetry GenAI semantic conventions: https://opentelemetry.io/docs/specs/semconv/gen-ai/

---

## 3. Design Goals

### 3.1 Functional goals

The service must:

1. Accept a query with project and optional session.
2. Return relevant memory.
3. Support optional file input.
4. Store raw conversation events.
5. Extract useful long-term memories.
6. Support session-only retrieval when `session` is provided.
7. Support project-level retrieval when `session` is not provided.
8. Return token and tracing metadata when requested.
9. Support future integration with multiple LLM apps.

### 3.2 Non-goals for MVP

Do not start with:

- Full knowledge graph engine.
- Complex multi-agent memory reflection.
- Automatic browser/screen memory.
- Heavy reranking pipeline.
- Real-time streaming memory extraction.
- Cross-tenant global shared memory.

These can be added later.

---

## 4. Core Memory Rules

### 4.1 Scope rule

```python
if session and not include_project_memory:
    search_scope = "session_only"
elif session and include_project_memory:
    search_scope = "session_plus_project"
elif not session:
    search_scope = "project_long_term"
```

Default behavior:

| Request | Search Behavior |
|---|---|
| `project` only | Search long-term project memory. |
| `project + session` | Search only that session memory. |
| `project + session + include_project_memory=true` | Search session memory and project memory. |
| `project + user_id + include_user_memory=true` | Include user-level memory if allowed. |

### 4.2 Manual rules vs generated memory

Use two separate concepts:

```text
Project rules:
    Reliable, manually created, high priority.

Generated memories:
    Useful recall, auto-created, lower priority.
```

Generated memories should not replace checked-in project instructions or admin-created rules.

### 4.3 Do not save every message as long-term memory

Save raw events, but only promote useful facts/rules/decisions into memory.

Good memory:

```text
The BusinessSight main analytics API should return structured analytics output; raw database rows should use a separate raw endpoint.
```

Bad memory:

```text
User talked about raw output.
```

### 4.4 Conflict handling

Never blindly overwrite old memory. Use supersession.

Example:

```json
{
  "old_memory": "The project uses OpenRouter.",
  "new_memory": "The project should use Runware models.",
  "relationship": "new_memory supersedes old_memory"
}
```

---

## 5. Recommended System Architecture

### 5.1 High-level architecture

```text
+--------------------------+
| Client / Agent / App     |
+------------+-------------+
             |
             v
+--------------------------+
| Memory API Gateway       |
| Auth, validation, rate   |
| limit, request_id        |
+------------+-------------+
             |
             v
+--------------------------+
| Memory Service Core      |
| Retrieval, write, files, |
| promotion, compaction    |
+------------+-------------+
             |
     +-------+-------+
     |               |
     v               v
+----------+   +----------------+
| Postgres |   | Google Gemini  |
| pgvector |   | Embeddings     |
+----------+   +----------------+
     |
     v
+--------------------------+
| Langfuse / OpenTelemetry |
| Trace, cost, tokens      |
+--------------------------+
```

### 5.2 D2 architecture diagram

```d2
client: Client / Agent / LLM App
api: Memory API Gateway
core: Memory Service Core
embed: Google Gemini Embeddings
store: PostgreSQL + pgvector
trace: Langfuse + OpenTelemetry
worker: Background Worker

client -> api: retrieve / events / files
api -> core: validated request
core -> embed: embed query or memory
core -> store: vector + metadata search
core -> trace: spans, tokens, costs
api -> client: memory context + meta

core -> worker: queue extraction / compaction
worker -> embed: embed extracted memories
worker -> store: persist memories
worker -> trace: background trace
```

### 5.3 Service modules

```text
memory_service/
    api/
        retrieve.py
        events.py
        files.py
        memories.py
        promotions.py
        stats.py
    services/
        retrieval_service.py
        memory_write_service.py
        embedding_service.py
        file_ingestion_service.py
        compaction_service.py
        tracing_service.py
        token_usage_service.py
        cost_service.py
    repositories/
        memory_repository.py
        event_repository.py
        file_repository.py
        trace_repository.py
    schemas/
        requests.py
        responses.py
        enums.py
    workers/
        extract_memory_job.py
        embed_file_chunks_job.py
        compact_session_job.py
```

---

## 6. Core Data Model

### 6.1 Entities

| Entity | Purpose |
|---|---|
| `Project` | Namespace for project-specific memory. |
| `Session` | Thread/conversation-specific short-term memory. |
| `MemoryEvent` | Raw user/assistant/tool/system event. |
| `MemoryItem` | Extracted memory unit. |
| `FileSource` | Uploaded file metadata. |
| `FileChunk` | Searchable file chunk with embedding. |
| `MemoryRelation` | Supersedes/duplicates/contradicts relationships. |
| `TraceRecord` | Internal trace and usage record. |

### 6.2 Memory scopes

```text
session   = short-term memory for one conversation/thread
project   = long-term memory for one project
user      = user-level preferences or history
global    = shared system-level memory, use carefully
temporary = request-only file/context memory
```

### 6.3 Memory types

```text
semantic       = facts and stable information
episodic       = past events, decisions, actions
procedural     = rules, workflows, instructions
summary        = compact conversation summary
document_chunk = chunk from uploaded file
rule           = manually created high-priority instruction
```

### 6.4 Suggested PostgreSQL schema

```sql
CREATE TABLE projects (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects(id),
    user_id TEXT NULL,
    title TEXT NULL,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE memory_events (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects(id),
    session_id TEXT NULL REFERENCES sessions(id),
    user_id TEXT NULL,
    source TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER DEFAULT 0,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE memory_items (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects(id),
    session_id TEXT NULL REFERENCES sessions(id),
    user_id TEXT NULL,
    scope TEXT NOT NULL,
    type TEXT NOT NULL,
    content TEXT NOT NULL,
    normalized_content TEXT NULL,
    importance_score NUMERIC(4,3) DEFAULT 0.500,
    confidence_score NUMERIC(4,3) DEFAULT 0.800,
    source_event_id UUID NULL REFERENCES memory_events(id),
    source_file_id UUID NULL,
    embedding vector(768),
    embedding_model TEXT NULL,
    embedding_dimensions INTEGER DEFAULT 768,
    metadata JSONB DEFAULT '{}',
    valid_from TIMESTAMPTZ NULL,
    valid_until TIMESTAMPTZ NULL,
    superseded_by UUID NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ NULL
);

CREATE TABLE file_sources (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects(id),
    session_id TEXT NULL REFERENCES sessions(id),
    user_id TEXT NULL,
    scope TEXT NOT NULL,
    file_name TEXT NOT NULL,
    mime_type TEXT NULL,
    checksum TEXT NOT NULL,
    storage_path TEXT NULL,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE file_chunks (
    id UUID PRIMARY KEY,
    file_id UUID NOT NULL REFERENCES file_sources(id),
    project_id UUID NOT NULL REFERENCES projects(id),
    session_id TEXT NULL REFERENCES sessions(id),
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    embedding vector(768),
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE memory_relations (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects(id),
    source_memory_id UUID NOT NULL REFERENCES memory_items(id),
    target_memory_id UUID NOT NULL REFERENCES memory_items(id),
    relation_type TEXT NOT NULL,
    reason TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### 6.5 Suggested indexes

```sql
CREATE INDEX memory_project_session_idx
ON memory_items(project_id, session_id, type)
WHERE deleted_at IS NULL;

CREATE INDEX memory_scope_idx
ON memory_items(project_id, scope, type)
WHERE deleted_at IS NULL;

CREATE INDEX memory_created_at_idx
ON memory_items(project_id, created_at DESC)
WHERE deleted_at IS NULL;

CREATE INDEX memory_embedding_hnsw_idx
ON memory_items
USING hnsw (embedding vector_cosine_ops);

CREATE INDEX file_chunk_embedding_hnsw_idx
ON file_chunks
USING hnsw (embedding vector_cosine_ops);
```

---

## 7. API Standards

### 7.1 Base URL

```http
/api/v1
```

### 7.2 Standard success envelope

```json
{
  "success": true,
  "data": {},
  "meta": {}
}
```

### 7.3 Standard success envelope without metadata

If `include_meta` is false or missing, omit `meta`:

```json
{
  "success": true,
  "data": {}
}
```

### 7.4 Standard error envelope

```json
{
  "success": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "project is required",
    "details": [
      {
        "field": "project",
        "issue": "This field is required."
      }
    ]
  },
  "meta": {
    "request_id": "req_01JZ...",
    "trace_id": "trace_01JZ..."
  }
}
```

### 7.5 Common metadata object

Return this only when `include_meta=true`.

```json
{
  "request_id": "req_01JZ...",
  "trace_id": "trace_01JZ...",
  "project": "businessight",
  "session": "session_123",
  "scope": "session",
  "latency_ms": 142,
  "usage": {
    "total_tokens": 812,
    "input_tokens": 812,
    "output_tokens": 0,
    "embedding_tokens": 812,
    "llm_prompt_tokens": 0,
    "llm_output_tokens": 0,
    "estimated": false
  },
  "models": {
    "embedding_model": "gemini-embedding-2",
    "embedding_dimensions": 768,
    "llm_model": null
  },
  "retrieval": {
    "strategy": "vector_hybrid",
    "limit": 8,
    "returned": 5,
    "min_score": 0.65,
    "reranked": false
  },
  "cost": {
    "currency": "USD",
    "embedding_cost": 0.00001,
    "llm_cost": 0,
    "total_cost": 0.00001
  }
}
```

### 7.6 Common request fields

| Field | Type | Required | Description |
|---|---:|---:|---|
| `project` | string | Yes | Project namespace. Example: `businessight`. |
| `session` | string/null | No | Session/thread ID. If provided, default retrieval is session-only. |
| `user_id` | string/null | No | User identifier for user-level memory. |
| `query` | string | Search endpoints | Natural-language query for retrieval. |
| `include_meta` | boolean | No | If true, include trace, token, cost, and retrieval stats. |
| `request_id` | string | No | Optional client-generated idempotency/debug ID. |
| `metadata` | object | No | Custom client metadata. |

---

## 8. API Endpoint Summary

| Method | Endpoint | Purpose | MVP |
|---|---|---|---|
| POST | `/api/v1/memory/retrieve` | Main memory search API | Yes |
| POST | `/api/v1/memory/events` | Store conversation/tool events | Yes |
| POST | `/api/v1/memory/files` | Ingest files into memory | Yes |
| POST | `/api/v1/memories` | Directly create memory | Yes |
| GET | `/api/v1/memories` | List/filter memories | Yes |
| GET | `/api/v1/memories/{memory_id}` | Read one memory | Yes |
| PATCH | `/api/v1/memories/{memory_id}` | Update memory | Yes |
| DELETE | `/api/v1/memories/{memory_id}` | Soft-delete memory | Yes |
| POST | `/api/v1/memory/promotions` | Promote session memory to project memory | Later |
| POST | `/api/v1/memory/sessions/{session_id}/compact` | Compact/summarize session | Later |
| GET | `/api/v1/memory/stats` | Project memory stats | Later |

---

# 9. API Contract: Retrieve Memory

## 9.1 Endpoint

```http
POST /api/v1/memory/retrieve
```

Use this endpoint before calling the main LLM. It returns relevant memory and optionally returns prompt-ready context.

## 9.2 Request

```json
{
  "query": "what did we decide about raw SQL output?",
  "project": "businessight",
  "session": "session_123",
  "include_project_memory": false,
  "include_user_memory": false,
  "types": ["semantic", "episodic", "procedural", "summary"],
  "limit": 8,
  "min_score": 0.65,
  "return_context": true,
  "context_format": "bullet",
  "include_raw": true,
  "include_meta": true
}
```

## 9.3 Request field descriptions

| Field | Type | Required | Default | Description |
|---|---:|---:|---:|---|
| `query` | string | Yes | - | Query used to search memory. |
| `project` | string | Yes | - | Project namespace. |
| `session` | string/null | No | null | Session ID. If present, search session memory only unless `include_project_memory=true`. |
| `include_project_memory` | boolean | No | false | Include project long-term memory with session memory. |
| `include_user_memory` | boolean | No | false | Include user-level memory if `user_id` is present. |
| `types` | array | No | all | Memory types to search. |
| `limit` | integer | No | 8 | Maximum returned memories. |
| `min_score` | float | No | 0.65 | Minimum retrieval similarity score. |
| `return_context` | boolean | No | true | Return prompt-ready memory context. |
| `context_format` | string | No | bullet | `bullet`, `markdown`, `json`, or `xml`. |
| `include_raw` | boolean | No | true | Return raw memory objects. |
| `include_meta` | boolean | No | false | Return tracing/token/cost metadata. |

## 9.4 Response

```json
{
  "success": true,
  "data": {
    "scope": "session",
    "project": "businessight",
    "session": "session_123",
    "context": "- The BusinessSight main analytics API should return structured analytics output, not only raw SQL rows.\n- Raw SQL rows should use a separate raw endpoint.",
    "memories": [
      {
        "id": "mem_01JZ9N",
        "type": "procedural",
        "scope": "session",
        "content": "The BusinessSight main analytics API should return structured analytics output, not only raw SQL rows.",
        "score": 0.91,
        "importance_score": 0.9,
        "confidence_score": 0.95,
        "source": {
          "type": "conversation",
          "event_id": "evt_01JZ9M"
        },
        "created_at": "2026-06-04T12:10:00Z",
        "updated_at": "2026-06-04T12:10:00Z"
      }
    ]
  },
  "meta": {
    "request_id": "req_01JZ9R",
    "trace_id": "trace_01JZ9R",
    "project": "businessight",
    "session": "session_123",
    "scope": "session",
    "latency_ms": 142,
    "usage": {
      "total_tokens": 812,
      "input_tokens": 812,
      "output_tokens": 0,
      "embedding_tokens": 812,
      "llm_prompt_tokens": 0,
      "llm_output_tokens": 0,
      "estimated": false
    },
    "models": {
      "embedding_model": "gemini-embedding-2",
      "embedding_dimensions": 768,
      "llm_model": null
    },
    "retrieval": {
      "strategy": "vector_hybrid",
      "limit": 8,
      "returned": 1,
      "min_score": 0.65,
      "reranked": false
    },
    "cost": {
      "currency": "USD",
      "embedding_cost": 0.00001,
      "llm_cost": 0,
      "total_cost": 0.00001
    }
  }
}
```

---

# 10. API Contract: Retrieve Memory With File

## 10.1 Endpoint

```http
POST /api/v1/memory/retrieve
Content-Type: multipart/form-data
```

Use this when the query includes a file. The file can be temporary or stored as session/project memory.

## 10.2 Multipart fields

| Field | Type | Required | Description |
|---|---:|---:|---|
| `payload` | JSON string | Yes | Same as retrieve request, plus file options. |
| `files[]` | file[] | No | One or more uploaded files. |

## 10.3 Payload example

```json
{
  "query": "understand this schema and return related memory",
  "project": "businessight",
  "session": "session_123",
  "file_scope": "session",
  "store_file": true,
  "extract_file_memories": true,
  "include_meta": true,
  "limit": 8,
  "return_context": true
}
```

## 10.4 Additional request fields

| Field | Type | Required | Default | Description |
|---|---:|---:|---:|---|
| `file_scope` | string | No | temporary | `temporary`, `session`, `project`, or `user`. |
| `store_file` | boolean | No | false | Store file chunks for future search. |
| `extract_file_memories` | boolean | No | false | Extract semantic/procedural memories from the file. |
| `chunking.strategy` | string | No | recursive | Chunking strategy. |
| `chunking.chunk_size` | integer | No | 1000 | Chunk size target. |
| `chunking.chunk_overlap` | integer | No | 150 | Chunk overlap. |

## 10.5 Response

```json
{
  "success": true,
  "data": {
    "scope": "session",
    "context": "- The uploaded schema describes booking, payment, and customer tables.\n- Existing project memory says the analytics API should return SQL and chart metadata.",
    "memories": [
      {
        "id": "mem_01JZ9N",
        "type": "procedural",
        "scope": "session",
        "content": "The analytics API should return SQL and chart metadata.",
        "score": 0.88
      }
    ],
    "files": [
      {
        "id": "file_01JZ9Q",
        "name": "schema.md",
        "stored": true,
        "scope": "session",
        "chunks_created": 24,
        "chunks_used": 4,
        "memories_extracted": 6
      }
    ]
  },
  "meta": {
    "request_id": "req_01JZ9R",
    "trace_id": "trace_01JZ9R",
    "latency_ms": 421,
    "usage": {
      "total_tokens": 18420,
      "input_tokens": 18420,
      "output_tokens": 0,
      "embedding_tokens": 18420,
      "llm_prompt_tokens": 0,
      "llm_output_tokens": 0,
      "estimated": false
    },
    "models": {
      "embedding_model": "gemini-embedding-2",
      "embedding_dimensions": 768
    }
  }
}
```

---

# 11. API Contract: Store Conversation/Event

## 11.1 Endpoint

```http
POST /api/v1/memory/events
```

Use this after a chat turn, tool result, or system event.

## 11.2 Request

```json
{
  "project": "businessight",
  "session": "session_123",
  "user_id": "user_001",
  "source": "chat",
  "messages": [
    {
      "role": "user",
      "content": "We are not just returning raw output. Raw output can have a different API."
    },
    {
      "role": "assistant",
      "content": "Understood. The main API should return structured analytics output."
    }
  ],
  "memory_write": {
    "mode": "background",
    "extract": true,
    "target_scope": "session",
    "allowed_types": ["semantic", "episodic", "procedural"]
  },
  "include_meta": true,
  "metadata": {
    "app": "businessight-api",
    "environment": "development"
  }
}
```

## 11.3 Request field descriptions

| Field | Type | Required | Default | Description |
|---|---:|---:|---:|---|
| `project` | string | Yes | - | Project namespace. |
| `session` | string/null | No | null | Session/thread ID. |
| `user_id` | string/null | No | null | User identifier. |
| `source` | string | Yes | - | `chat`, `tool`, `system`, `api`, `file`, `manual`. |
| `messages` | array | Yes | - | Messages/events to store. |
| `memory_write.mode` | string | No | background | `none`, `sync`, or `background`. |
| `memory_write.extract` | boolean | No | true | Whether to extract memory candidates. |
| `memory_write.target_scope` | string | No | session | `session`, `project`, or `user`. |
| `memory_write.allowed_types` | array | No | all | Allowed extracted memory types. |
| `include_meta` | boolean | No | false | Include tracing/token metadata. |

## 11.4 Response

```json
{
  "success": true,
  "data": {
    "event_id": "evt_01JZ9M",
    "stored_messages": 2,
    "memory_write": {
      "mode": "background",
      "status": "queued",
      "job_id": "job_01JZ9N"
    }
  },
  "meta": {
    "request_id": "req_01JZ9M",
    "trace_id": "trace_01JZ9M",
    "latency_ms": 42,
    "usage": {
      "total_tokens": 118,
      "input_tokens": 118,
      "output_tokens": 0,
      "embedding_tokens": 0,
      "llm_prompt_tokens": 0,
      "llm_output_tokens": 0,
      "estimated": true
    }
  }
}
```

---

# 12. API Contract: Create Memory Directly

## 12.1 Endpoint

```http
POST /api/v1/memories
```

Use this when the caller already knows the memory to save.

## 12.2 Request

```json
{
  "project": "businessight",
  "session": null,
  "user_id": "user_001",
  "scope": "project",
  "type": "procedural",
  "content": "For BusinessSight, use service/factory architecture and avoid unnecessary complexity.",
  "importance_score": 0.9,
  "confidence_score": 1.0,
  "embed": true,
  "include_meta": true,
  "metadata": {
    "source": "manual",
    "created_by": "user"
  }
}
```

## 12.3 Response

```json
{
  "success": true,
  "data": {
    "memory": {
      "id": "mem_01JZ9X",
      "project": "businessight",
      "session": null,
      "scope": "project",
      "type": "procedural",
      "content": "For BusinessSight, use service/factory architecture and avoid unnecessary complexity.",
      "importance_score": 0.9,
      "confidence_score": 1.0,
      "embedding_status": "completed",
      "created_at": "2026-06-04T12:25:00Z"
    }
  },
  "meta": {
    "request_id": "req_01JZ9X",
    "trace_id": "trace_01JZ9X",
    "latency_ms": 91,
    "usage": {
      "total_tokens": 18,
      "input_tokens": 18,
      "output_tokens": 0,
      "embedding_tokens": 18,
      "estimated": false
    },
    "models": {
      "embedding_model": "gemini-embedding-2",
      "embedding_dimensions": 768
    }
  }
}
```

---

# 13. API Contract: Ingest Files

## 13.1 Endpoint

```http
POST /api/v1/memory/files
Content-Type: multipart/form-data
```

Use this when a file should become searchable memory.

## 13.2 Payload

```json
{
  "project": "businessight",
  "session": "session_123",
  "scope": "session",
  "chunking": {
    "strategy": "recursive",
    "chunk_size": 1000,
    "chunk_overlap": 150
  },
  "extract_memories": true,
  "include_meta": true
}
```

## 13.3 Files

```text
files[] = schema.md
files[] = notes.pdf
```

## 13.4 Response

```json
{
  "success": true,
  "data": {
    "files": [
      {
        "id": "file_01JZAA",
        "name": "schema.md",
        "mime_type": "text/markdown",
        "scope": "session",
        "status": "processed",
        "checksum": "sha256:abc123",
        "chunks_created": 24,
        "memories_extracted": 6
      }
    ]
  },
  "meta": {
    "request_id": "req_01JZAA",
    "trace_id": "trace_01JZAA",
    "latency_ms": 832,
    "usage": {
      "total_tokens": 18420,
      "input_tokens": 18420,
      "output_tokens": 0,
      "embedding_tokens": 18420,
      "llm_prompt_tokens": 0,
      "llm_output_tokens": 0,
      "estimated": false
    },
    "models": {
      "embedding_model": "gemini-embedding-2",
      "embedding_dimensions": 768
    }
  }
}
```

---

# 14. API Contract: List Memories

## 14.1 Endpoint

```http
GET /api/v1/memories
```

## 14.2 Query example

```http
GET /api/v1/memories?project=businessight&session=session_123&type=procedural&limit=20&include_meta=true
```

## 14.3 Query parameters

| Parameter | Type | Required | Description |
|---|---:|---:|---|
| `project` | string | Yes | Project namespace. |
| `session` | string | No | Filter by session. |
| `scope` | string | No | `session`, `project`, `user`, `global`. |
| `type` | string | No | Memory type. |
| `limit` | integer | No | Page size. |
| `cursor` | string | No | Pagination cursor. |
| `include_meta` | boolean | No | Include tracing metadata. |

## 14.4 Response

```json
{
  "success": true,
  "data": {
    "items": [
      {
        "id": "mem_01JZ9N",
        "type": "procedural",
        "scope": "session",
        "content": "The main analytics API should return structured analytics output.",
        "importance_score": 0.8,
        "confidence_score": 0.95,
        "created_at": "2026-06-04T12:10:00Z"
      }
    ],
    "pagination": {
      "limit": 20,
      "next_cursor": null,
      "has_more": false
    }
  },
  "meta": {
    "request_id": "req_01JZAD",
    "trace_id": "trace_01JZAD",
    "latency_ms": 31
  }
}
```

---

# 15. API Contract: Read One Memory

## 15.1 Endpoint

```http
GET /api/v1/memories/{memory_id}
```

## 15.2 Response

```json
{
  "success": true,
  "data": {
    "memory": {
      "id": "mem_01JZ9N",
      "project": "businessight",
      "session": "session_123",
      "scope": "session",
      "type": "procedural",
      "content": "The main analytics API should return structured analytics output.",
      "importance_score": 0.8,
      "confidence_score": 0.95,
      "metadata": {},
      "created_at": "2026-06-04T12:10:00Z",
      "updated_at": "2026-06-04T12:10:00Z"
    }
  }
}
```

---

# 16. API Contract: Update Memory

## 16.1 Endpoint

```http
PATCH /api/v1/memories/{memory_id}
```

## 16.2 Request

```json
{
  "content": "The main analytics API should return structured analytics output; raw database rows should use a separate raw endpoint.",
  "importance_score": 0.95,
  "confidence_score": 1.0,
  "reembed": true,
  "include_meta": true
}
```

## 16.3 Response

```json
{
  "success": true,
  "data": {
    "memory": {
      "id": "mem_01JZ9N",
      "content": "The main analytics API should return structured analytics output; raw database rows should use a separate raw endpoint.",
      "embedding_status": "updated",
      "updated_at": "2026-06-04T12:40:00Z"
    }
  },
  "meta": {
    "request_id": "req_01JZAE",
    "trace_id": "trace_01JZAE",
    "latency_ms": 89,
    "usage": {
      "total_tokens": 23,
      "input_tokens": 23,
      "output_tokens": 0,
      "embedding_tokens": 23,
      "estimated": false
    }
  }
}
```

---

# 17. API Contract: Delete Memory

## 17.1 Endpoint

```http
DELETE /api/v1/memories/{memory_id}
```

Use soft delete.

## 17.2 Request

```json
{
  "reason": "outdated",
  "include_meta": true
}
```

## 17.3 Response

```json
{
  "success": true,
  "data": {
    "id": "mem_01JZ9N",
    "deleted": true,
    "deleted_at": "2026-06-04T12:45:00Z"
  },
  "meta": {
    "request_id": "req_01JZAF",
    "trace_id": "trace_01JZAF",
    "latency_ms": 28
  }
}
```

---

# 18. API Contract: Promote Memory

## 18.1 Endpoint

```http
POST /api/v1/memory/promotions
```

Use this when a session memory becomes long-term project memory.

## 18.2 Request

```json
{
  "project": "businessight",
  "session": "session_123",
  "memory_ids": ["mem_01JZ9N", "mem_01JZ9P"],
  "target_scope": "project",
  "include_meta": true
}
```

## 18.3 Response

```json
{
  "success": true,
  "data": {
    "promoted": [
      {
        "old_memory_id": "mem_01JZ9N",
        "new_memory_id": "mem_01JZAB",
        "from_scope": "session",
        "to_scope": "project"
      }
    ],
    "skipped": []
  },
  "meta": {
    "request_id": "req_01JZAB",
    "trace_id": "trace_01JZAB",
    "latency_ms": 63,
    "usage": {
      "total_tokens": 0,
      "input_tokens": 0,
      "output_tokens": 0,
      "embedding_tokens": 0,
      "estimated": false
    }
  }
}
```

---

# 19. API Contract: Compact Session

## 19.1 Endpoint

```http
POST /api/v1/memory/sessions/{session_id}/compact
```

Use this to summarize a long session and reduce retrieval noise.

## 19.2 Request

```json
{
  "project": "businessight",
  "summary_type": "running_summary",
  "target_scope": "session",
  "replace_old_summaries": true,
  "include_meta": true
}
```

## 19.3 Response

```json
{
  "success": true,
  "data": {
    "session": "session_123",
    "summary_memory_id": "mem_summary_01JZAC",
    "summary": "The session focused on designing an LLM memory service with project/session memory, Google embeddings, pgvector storage, and Langfuse tracing.",
    "messages_compacted": 42,
    "old_summaries_replaced": 1
  },
  "meta": {
    "request_id": "req_01JZAC",
    "trace_id": "trace_01JZAC",
    "latency_ms": 721,
    "usage": {
      "total_tokens": 3480,
      "input_tokens": 3100,
      "output_tokens": 380,
      "embedding_tokens": 380,
      "llm_prompt_tokens": 3100,
      "llm_output_tokens": 380,
      "estimated": false
    },
    "models": {
      "llm_model": "gemini-2.5-flash",
      "embedding_model": "gemini-embedding-2"
    }
  }
}
```

---

# 20. API Contract: Memory Stats

## 20.1 Endpoint

```http
GET /api/v1/memory/stats
```

## 20.2 Example

```http
GET /api/v1/memory/stats?project=businessight&include_meta=true
```

## 20.3 Response

```json
{
  "success": true,
  "data": {
    "project": "businessight",
    "counts": {
      "total_memories": 1280,
      "session_memories": 930,
      "project_memories": 210,
      "user_memories": 140,
      "semantic": 620,
      "episodic": 390,
      "procedural": 180,
      "summaries": 90
    },
    "files": {
      "total_files": 42,
      "total_chunks": 2400
    },
    "storage": {
      "embedding_dimensions": 768,
      "vector_index": "hnsw",
      "database": "postgresql_pgvector"
    }
  },
  "meta": {
    "request_id": "req_01JZAG",
    "trace_id": "trace_01JZAG",
    "latency_ms": 55
  }
}
```

---

# 21. Retrieval Algorithm

## 21.1 Basic vector retrieval

```text
1. Validate project/session.
2. Normalize query.
3. Count query tokens.
4. Generate query embedding.
5. Build metadata filters.
6. Run vector search.
7. Filter by min_score.
8. Sort by score + importance + recency.
9. Build prompt-ready context.
10. Return data and optional meta.
```

## 21.2 Suggested scoring formula

```text
final_score =
    0.70 * vector_similarity
  + 0.15 * importance_score
  + 0.10 * confidence_score
  + 0.05 * recency_score
```

## 21.3 Retrieval SQL example

```sql
SELECT
    id,
    type,
    scope,
    content,
    importance_score,
    confidence_score,
    1 - (embedding <=> :query_embedding) AS similarity
FROM memory_items
WHERE project_id = :project_id
  AND deleted_at IS NULL
  AND superseded_by IS NULL
  AND scope = :scope
  AND (:session_id IS NULL OR session_id = :session_id)
ORDER BY embedding <=> :query_embedding
LIMIT :limit;
```

---

# 22. Memory Write Algorithm

## 22.1 Event ingestion

```text
1. Store raw messages in memory_events.
2. If memory_write.mode = none, stop.
3. If sync, extract immediately.
4. If background, enqueue extraction job.
```

## 22.2 Memory extraction

```text
1. Read recent event context.
2. Ask extraction model to produce atomic memories.
3. Classify each memory:
   - semantic
   - episodic
   - procedural
   - summary
4. Reject low-value memories.
5. Deduplicate using vector similarity and normalized text.
6. Check conflict with existing memories.
7. Embed final memories.
8. Store memory_items.
9. Trace the full pipeline.
```

## 22.3 Extraction output format

```json
[
  {
    "type": "procedural",
    "scope": "project",
    "content": "For BusinessSight, use service/factory architecture and avoid unnecessary complexity.",
    "importance_score": 0.9,
    "confidence_score": 0.95,
    "reason": "User gave a stable project architecture preference."
  }
]
```

---

# 23. Token, Cost, and Metadata Design

## 23.1 Token fields

| Field | Description |
|---|---|
| `input_tokens` | Tokens sent to embedding or LLM provider. |
| `output_tokens` | Tokens generated by an LLM. Usually 0 for retrieval-only API. |
| `embedding_tokens` | Tokens used for embedding. |
| `llm_prompt_tokens` | Tokens sent to memory extraction/summarization LLM. |
| `llm_output_tokens` | Tokens generated by extraction/summarization LLM. |
| `total_tokens` | Sum of token usage fields. |
| `estimated` | True when exact provider usage is unavailable. |

## 23.2 When to return meta

If request has:

```json
{
  "include_meta": true
}
```

Return:

```json
{
  "meta": {
    "request_id": "...",
    "trace_id": "...",
    "latency_ms": 0,
    "usage": {},
    "models": {},
    "retrieval": {},
    "cost": {}
  }
}
```

If `include_meta=false`, response should be:

```json
{
  "success": true,
  "data": {}
}
```

No `meta` key.

---

# 24. Tracing Design

## 24.1 Retrieve trace

```text
memory.retrieve
    ├── validate_request
    ├── count_tokens
    ├── embed_query
    ├── vector_search
    ├── rerank_optional
    ├── build_context
    └── response
```

Trace attributes:

```json
{
  "project": "businessight",
  "session": "session_123",
  "memory.scope": "session",
  "memory.limit": 8,
  "embedding.model": "gemini-embedding-2",
  "embedding.dimensions": 768,
  "vector.database": "pgvector",
  "latency_ms": 142
}
```

## 24.2 Write trace

```text
memory.write
    ├── store_raw_event
    ├── extract_memory_candidates
    ├── classify_memory_type
    ├── deduplicate
    ├── conflict_check
    ├── embed_memory
    └── persist_memory
```

## 24.3 File trace

```text
memory.file_ingest
    ├── receive_file
    ├── checksum
    ├── extract_text
    ├── chunk_text
    ├── embed_chunks
    ├── optional_extract_memories
    └── persist_chunks
```

---

# 25. Security and Privacy

## 25.1 Required controls

- Tenant/project isolation.
- API key or OAuth authentication.
- Per-project rate limits.
- File size limits.
- MIME type validation.
- Secret detection before saving generated memories.
- Soft deletion.
- Audit logs.
- PII handling policy.
- Encryption at rest.
- Restrict global memory access.

## 25.2 Sensitive memory handling

Generated memory should not store:

- API keys.
- Passwords.
- Access tokens.
- Private keys.
- Raw credentials.
- Payment data.
- Personal sensitive information unless explicitly required and allowed.

---

# 26. MVP Implementation Plan

## Phase 1: Core retrieval

Build:

```text
POST /api/v1/memory/retrieve
POST /api/v1/memories
GET  /api/v1/memories
```

Use:

```text
PostgreSQL + pgvector
Google Gemini Embeddings
Langfuse tracing
```

## Phase 2: Event storage and background extraction

Build:

```text
POST /api/v1/memory/events
Background memory extraction job
Deduplication
Token/cost metadata
```

## Phase 3: File memory

Build:

```text
POST /api/v1/memory/files
Text/markdown/json/csv support
PDF support later
```

## Phase 4: Memory maintenance

Build:

```text
PATCH /api/v1/memories/{id}
DELETE /api/v1/memories/{id}
POST /api/v1/memory/promotions
POST /api/v1/memory/sessions/{id}/compact
```

## Phase 5: Advanced memory

Add later:

```text
Temporal relations
Graph memory
Hybrid BM25 + vector search
Reranking
Policy-based memory extraction
Memory evaluation tests
```

---

# 27. Recommended MVP API Set

Start with:

```http
POST /api/v1/memory/retrieve
POST /api/v1/memory/events
POST /api/v1/memory/files
POST /api/v1/memories
GET  /api/v1/memories
GET  /api/v1/memories/{memory_id}
PATCH /api/v1/memories/{memory_id}
DELETE /api/v1/memories/{memory_id}
```

Add later:

```http
POST /api/v1/memory/promotions
POST /api/v1/memory/sessions/{session_id}/compact
GET  /api/v1/memory/stats
```

---

# 28. Final Recommendation

Use this architecture:

```text
Backend: Django REST Framework or FastAPI
Database: PostgreSQL + pgvector
Embedding: Google gemini-embedding-2
Embedding dimensions: 768
Tracing: Langfuse + OpenTelemetry
Memory scopes: session, project, user, global, temporary
Memory types: semantic, episodic, procedural, summary, document_chunk, rule
Retrieval: metadata filters + vector search + optional rerank
Write pipeline: raw events + background extraction + dedupe + embed + persist
File pipeline: extract text + chunk + embed + optional memory extraction
```

The most important design decision is to keep retrieval simple but memory storage structured. The external API can remain easy:

```json
{
  "query": "what did we decide about raw SQL output?",
  "project": "businessight",
  "session": "session_123",
  "include_meta": true
}
```

But internally the service should have clean separation between:

```text
retrieval
raw event storage
memory extraction
file ingestion
promotion
compaction
tracing
cost tracking
```

That gives you a simple API now and a scalable memory platform later.

---

# 29. References

1. LangGraph memory concepts: https://docs.langchain.com/oss/python/concepts/memory  
2. LangGraph long-term memory: https://docs.langchain.com/oss/python/langchain/long-term-memory  
3. Codex memories: https://developers.openai.com/codex/memories  
4. Codex AGENTS.md guide: https://developers.openai.com/codex/guides/agents-md  
5. Claude Code memory: https://code.claude.com/docs/en/memory  
6. Windsurf Cascade memories: https://docs.windsurf.com/windsurf/cascade/memories  
7. Zep concepts: https://help.getzep.com/concepts  
8. Zep paper: https://arxiv.org/abs/2501.13956  
9. Gemini Embeddings guide: https://ai.google.dev/gemini-api/docs/embeddings  
10. Gemini Embedding 2: https://ai.google.dev/gemini-api/docs/models/gemini-embedding-2  
11. Gemini token counting: https://ai.google.dev/gemini-api/docs/tokens  
12. pgvector: https://github.com/pgvector/pgvector  
13. Langfuse observability overview: https://langfuse.com/docs/observability/overview  
14. Langfuse token and cost tracking: https://langfuse.com/docs/observability/features/token-and-cost-tracking  
15. OpenTelemetry GenAI semantic conventions: https://opentelemetry.io/docs/specs/semconv/gen-ai/
