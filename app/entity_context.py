"""Conversation-owned, in-memory entity references; not an authorization layer."""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EntityProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    source_tool: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z][A-Za-z0-9_.-]*$")
    operation: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z][A-Za-z0-9_.-]*$")
    request_id: str | None = Field(default=None, min_length=1, max_length=100)


class EntityReference(BaseModel):
    """Bounded metadata about an observed entity; it carries no permissions."""
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    entity_id: str = Field(min_length=1, max_length=36)
    conversation_id: str = Field(min_length=1, max_length=36)
    entity_type: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*(?::[a-z][a-z0-9_]*)?$")
    source_domain: str = Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    external_id: str | None = Field(default=None, min_length=1, max_length=512)
    label: str = Field(min_length=1, max_length=256)
    attributes: dict[str, str | int | float | bool | None] = Field(default_factory=dict, max_length=16)
    provenance: EntityProvenance
    created_at: datetime
    last_referenced_at: datetime
    expires_at: datetime | None = None

    @field_validator("entity_id", "conversation_id")
    @classmethod
    def canonical_uuid(cls, value: str) -> str:
        parsed = UUID(value)
        if str(parsed) != value:
            raise ValueError("identifier must be a canonical UUID")
        return value

    @field_validator("label", "external_id")
    @classmethod
    def no_blank_or_control(cls, value: str | None) -> str | None:
        if value is not None and (not value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value)):
            raise ValueError("must be nonblank and contain no control characters")
        return value

    @field_validator("created_at", "last_referenced_at", "expires_at")
    @classmethod
    def aware_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must be timezone-aware")
        return value.astimezone(timezone.utc)

    @field_validator("attributes")
    @classmethod
    def bounded_metadata(cls, value):
        forbidden = re.compile(r"(?:token|secret|password|credential|authorization|api_?key|content|transcript)", re.I)
        for key, item in value.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", key) or forbidden.search(key):
                raise ValueError("invalid or sensitive attribute key")
            if isinstance(item, str) and (len(item) > 256 or any(ord(c) < 32 or ord(c) == 127 for c in item)):
                raise ValueError("attribute text is too long or contains control characters")
            if isinstance(item, float) and not math.isfinite(item):
                raise ValueError("attribute numbers must be finite")
        return value

    @model_validator(mode="after")
    def chronological(self):
        if self.last_referenced_at < self.created_at:
            raise ValueError("last reference precedes creation")
        if self.expires_at is not None and self.expires_at <= self.created_at:
            raise ValueError("expiry must follow creation")
        return self


class EntityIndex:
    """One owner's short-lived references, independent of operational context."""
    def __init__(self, conversation_id: str, *, ttl_seconds: float = 3600,
                 max_entities: int = 50, clock: Callable[[], datetime] | None = None):
        if str(UUID(conversation_id)) != conversation_id:
            raise ValueError("conversation ID must be a canonical UUID")
        if (not isinstance(ttl_seconds, (int, float)) or isinstance(ttl_seconds, bool)
                or not math.isfinite(ttl_seconds) or not 0 < ttl_seconds <= 86400):
            raise ValueError("entity TTL must be within (0, 86400] seconds")
        if type(max_entities) is not int or not 1 <= max_entities <= 1000:
            raise ValueError("entity limit must be between 1 and 1000")
        self._owner = conversation_id
        self._ttl = timedelta(seconds=ttl_seconds)
        self._limit = max_entities
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._entities: dict[str, EntityReference] = {}
        self._closed = False

    def _now(self) -> datetime:
        if self._closed:
            raise RuntimeError("entity index is closed")
        value = self._clock()
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("entity clock must return an aware datetime")
        return value.astimezone(timezone.utc)

    def register(self, entity: EntityReference) -> EntityReference:
        if not isinstance(entity, EntityReference):
            raise TypeError("register requires a validated EntityReference")
        # Revalidate a deep copy: frozen Pydantic models can still contain mutable dicts.
        candidate = EntityReference.model_validate(entity.model_dump())
        now = self._now()
        if candidate.conversation_id != self._owner:
            raise ValueError("entity belongs to another conversation")
        if candidate.created_at > now or candidate.last_referenced_at > now:
            raise ValueError("entity timestamps cannot be in the future")
        deadline = min(candidate.expires_at or candidate.created_at + self._ttl, candidate.created_at + self._ttl)
        if deadline <= now:
            raise ValueError("cannot register an expired entity")
        if candidate.entity_id in self._entities:
            raise ValueError("duplicate entity ID")
        # Check all conditions before mutating, including against expired entries.
        alive = {key: value for key, value in self._entities.items() if value.expires_at > now}
        if len(alive) >= self._limit:
            raise ValueError("entity index is full")
        candidate = candidate.model_copy(update={"expires_at": deadline}, deep=True)
        self._entities = {**alive, candidate.entity_id: candidate}
        return candidate.model_copy(deep=True)

    def upsert(self, entity: EntityReference) -> EntityReference:
        """Update an exact external identity while retaining its original provenance and expiry."""
        if not isinstance(entity, EntityReference):
            raise TypeError("upsert requires a validated EntityReference")
        candidate = EntityReference.model_validate(entity.model_dump())
        now = self._now()
        if candidate.conversation_id != self._owner:
            raise ValueError("entity belongs to another conversation")
        if candidate.created_at > now or candidate.last_referenced_at > now:
            raise ValueError("entity timestamps cannot be in the future")
        if min(candidate.expires_at or candidate.created_at + self._ttl, candidate.created_at + self._ttl) <= now:
            raise ValueError("cannot upsert an expired entity")
        if candidate.external_id is None:
            raise ValueError("upsert requires an external ID")
        matches = [item for item in self.by_external_id(candidate.source_domain, candidate.external_id)
                   if item.entity_type == candidate.entity_type]
        if not matches:
            return self.register(candidate)
        original = matches[0]
        if now < original.last_referenced_at:
            raise ValueError("entity clock moved backwards")
        data = original.model_dump()
        data.update(label=candidate.label, attributes={**original.attributes, **candidate.attributes},
                    last_referenced_at=now)
        updated = EntityReference.model_validate(data)
        self._entities[original.entity_id] = updated.model_copy(deep=True)
        return updated.model_copy(deep=True)

    def get(self, entity_id: str) -> EntityReference | None:
        item = self._entities.get(entity_id)
        if item is None or item.expires_at <= self._now():
            return None
        return item.model_copy(deep=True)

    def recent(self, *, entity_type: str | None = None, limit: int | None = None) -> list[EntityReference]:
        if limit is None:
            limit = self._limit
        if type(limit) is not int or not 1 <= limit <= self._limit:
            raise ValueError("invalid entity result limit")
        now = self._now()
        values = [item for item in reversed(list(self._entities.values()))
                  if item.expires_at > now and (entity_type is None or item.entity_type == entity_type)]
        values.sort(key=lambda item: (item.last_referenced_at, item.created_at), reverse=True)
        return [item.model_copy(deep=True) for item in values[:limit]]

    def by_type(self, entity_type: str) -> list[EntityReference]:
        return self.recent(entity_type=entity_type, limit=self._limit)

    def by_external_id(self, source_domain: str, external_id: str) -> list[EntityReference]:
        return [item for item in self.recent(limit=self._limit)
                if item.source_domain == source_domain and item.external_id == external_id]

    def touch(self, entity_id: str) -> EntityReference | None:
        now = self._now()
        item = self._entities.get(entity_id)
        if item is None or item.expires_at <= now:
            return None
        if now < item.last_referenced_at:
            raise ValueError("entity clock moved backwards")
        updated = item.model_copy(update={"last_referenced_at": now}, deep=True)
        self._entities[entity_id] = updated
        return updated.model_copy(deep=True)

    def is_expired(self, entity_id: str) -> bool:
        item = self._entities.get(entity_id)
        return item is None or item.expires_at <= self._now()

    def remove_expired(self) -> int:
        now = self._now()
        expired = [key for key, item in self._entities.items() if item.expires_at <= now]
        for key in expired:
            del self._entities[key]
        return len(expired)

    def clear(self) -> None:
        self._entities.clear()

    def close(self) -> None:
        self._entities.clear()
        self._closed = True
