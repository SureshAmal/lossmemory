from django.db import models


class MemoryScope(models.TextChoices):
    SESSION = "session", "Session"
    PROJECT = "project", "Project"
    USER = "user", "User"
    GLOBAL = "global", "Global"
    TEMPORARY = "temporary", "Temporary"


class MemoryType(models.TextChoices):
    SEMANTIC = "semantic", "Semantic"
    EPISODIC = "episodic", "Episodic"
    PROCEDURAL = "procedural", "Procedural"
    SUMMARY = "summary", "Summary"
    DOCUMENT_CHUNK = "document_chunk", "Document chunk"
    RULE = "rule", "Rule"


class EventRole(models.TextChoices):
    USER = "user", "User"
    ASSISTANT = "assistant", "Assistant"
    SYSTEM = "system", "System"
    TOOL = "tool", "Tool"


class EventSource(models.TextChoices):
    CHAT = "chat", "Chat"
    TOOL = "tool", "Tool"
    SYSTEM = "system", "System"
    API = "api", "API"
    FILE = "file", "File"
    MANUAL = "manual", "Manual"


class RelationType(models.TextChoices):
    SUPERSEDES = "supersedes", "Supersedes"
    DUPLICATES = "duplicates", "Duplicates"
    CONTRADICTS = "contradicts", "Contradicts"
    SUPPORTS = "supports", "Supports"
    RELATED_TO = "related_to", "Related to"
