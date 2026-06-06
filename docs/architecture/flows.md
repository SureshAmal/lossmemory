# Memory Service Flows

This document explains the main internal flows in Lossmemory.

## Retrieval Flow

```text
Client
  |
  | POST /api/v1/memory/retrieve
  v
RetrieveMemoryView
  |
  v
RetrieveMemorySerializer
  |
  v
RetrievalService
  |
  |-- ProjectRepository.get_or_create_project
  |-- ProjectRepository.get_or_create_session
  |-- EmbeddingService.embed_query
  |-- MemoryRepository.retrieve
  |-- TracingService.persist
  v
ResponseFactory.success
```

Retrieval uses the scope rules below:

```text
project only
  -> project memory

project + session
  -> session memory

project + session + include_project_memory=true
  -> session memory plus project memory

project + user_id + include_user_memory=true
  -> includes user memory
```

## Event Write and Extraction Flow

```text
Client
  |
  | POST /api/v1/memory/events
  v
StoreEventsView
  |
  v
StoreEventsSerializer
  |
  v
MemoryWriteService.store_events
  |
  |-- Store raw MemoryEvent rows
  |-- Evaluate memory_write options
  |-- Extract candidates
  |-- Filter sensitive or low-value candidates
  |-- Deduplicate by normalized content
  |-- Embed accepted memories
  |-- Store MemoryItem rows
  |-- Persist TraceRecord
  v
ResponseFactory.success
```

The write pipeline deliberately separates raw event storage from long-term memory extraction. Raw events preserve full context; generated memories are compact, durable, and retrieval-friendly.

## File Ingestion Flow

```text
Client
  |
  | POST /api/v1/memory/files
  v
FileIngestView
  |
  v
FileIngestSerializer
  |
  v
FileIngestionService.ingest
  |
  |-- Validate payload
  |-- Compute file checksum
  |-- Store uploaded file
  |-- Decode UTF-8 text
  |-- Chunk text
  |-- Embed chunks
  |-- Store FileChunk rows
  |-- Optionally extract file memories
  |-- Persist TraceRecord
  v
ResponseFactory.success
```

## Tracing Flow

```text
Service method
  |
  v
TracingService.trace
  |
  |-- Create request_id and trace_id
  |-- Start Langfuse observation if configured
  |-- Run service logic
  |-- Persist TraceRecord
  |-- Flush Langfuse client if configured
  v
API meta response when include_meta=true
```

Local traces are always persisted when the service has project context. Langfuse is optional.

## Embedding Flow

```text
Text
  |
  v
EmbeddingService
  |
  |-- Gemini embedding API when GOOGLE_API_KEY exists
  |-- deterministic local fallback when GOOGLE_API_KEY is empty
  v
vector(768)
  |
  v
PostgreSQL + pgvector
```

The deterministic fallback is intended only for development and smoke tests.

## Layering Rule

```text
api/views
  -> api/serializers
  -> services
  -> repositories
  -> models
```

Do not put business logic in views.

Do not put provider calls in serializers.

Do not put query construction in views.
