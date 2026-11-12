from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.entity_context import EntityIndex, EntityProvenance, EntityReference
from app.session import ConversationState, PendingClarification
from app.policy import PolicyAction, PolicyEngine, RiskLevel

NOW = datetime(2026, 11, 9, tzinfo=timezone.utc)

class Clock:
    def __init__(self): self.value = NOW
    def __call__(self): return self.value
    def advance(self, seconds): self.value += timedelta(seconds=seconds)


def entity(owner, **overrides):
    data = dict(entity_id=str(uuid4()), conversation_id=owner, entity_type="video", source_domain="youtube",
                external_id="-AbcDEF1234", label="Video", attributes={"rank": 1, "verified": True},
                provenance=EntityProvenance(source_tool="youtube_search", operation="search", request_id="request-1"),
                created_at=NOW, last_referenced_at=NOW)
    data.update(overrides)
    return EntityReference(**data)


def test_valid_model_and_provenance():
    state = ConversationState(entity_clock=Clock())
    item = entity(state.conversation_id)
    assert item.provenance.source_tool == "youtube_search" and item.provenance.request_id == "request-1"
    assert item.external_id == "-AbcDEF1234"
    assert entity(state.conversation_id, entity_type="new_domain:article", source_domain="new_domain").entity_type == "new_domain:article"


@pytest.mark.parametrize("change", [
    {"entity_type": "not valid!"}, {"source_domain": "bad/domain"}, {"conversation_id": "bad"},
    {"entity_id": ""}, {"label": "   "}, {"external_id": ""}, {"attributes": {"nested": {"x": 1}}},
    {"attributes": {"api_key": "sensitive"}}, {"attributes": {"note": "x" * 257}},
    {"attributes": {"number": float("nan")}}, {"created_at": datetime(2026, 1, 1)},
])
def test_invalid_model_is_rejected(change):
    with pytest.raises((ValidationError, ValueError)):
        entity(str(uuid4()), **change)


def test_registration_retrieval_types_and_external_ids():
    clock = Clock()
    state = ConversationState(entity_clock=clock)
    first = entity(state.conversation_id)
    other = entity(state.conversation_id, entity_type="file", source_domain="filesystem", external_id="C:/Work/Case.txt")
    state.entities.register(first)
    state.entities.register(other)
    assert state.entities.get(first.entity_id) == state.entities.by_external_id("youtube", "-AbcDEF1234")[0]
    assert not state.entities.by_external_id("youtube", "-abcdef1234")
    assert state.entities.by_type("file")[0].entity_id == other.entity_id
    assert len(state.entities.by_type("video")) == 1
    assert len(state.entities.recent()) == 2


def test_multiple_same_type_and_duplicate_rules():
    state = ConversationState(entity_clock=Clock())
    first, second = entity(state.conversation_id), entity(state.conversation_id)
    state.entities.register(first)
    state.entities.register(second)
    assert len(state.entities.by_type("video")) == 2
    assert len(state.entities.by_external_id("youtube", first.external_id)) == 2
    with pytest.raises(ValueError, match="duplicate"):
        state.entities.register(first)
    assert len(state.entities.recent()) == 2


def test_recent_touch_fixed_expiration_and_cleanup():
    clock = Clock()
    state = ConversationState(entity_clock=clock, entity_ttl_seconds=10)
    first = entity(state.conversation_id)
    state.entities.register(first)
    clock.advance(2)
    second = entity(state.conversation_id, created_at=clock.value, last_referenced_at=clock.value)
    state.entities.register(second)
    assert state.entities.recent()[0].entity_id == second.entity_id
    clock.advance(2)
    touched = state.entities.touch(first.entity_id)
    assert touched.last_referenced_at == clock.value and state.entities.recent()[0].entity_id == first.entity_id
    assert touched.expires_at == NOW + timedelta(seconds=10)
    clock.advance(6)
    assert state.entities.is_expired(first.entity_id)
    assert state.entities.get(first.entity_id) is None and state.entities.touch(first.entity_id) is None
    assert state.entities.remove_expired() == 1
    assert state.entities.get(second.entity_id) is not None


def test_explicit_expiry_is_capped_and_old_entities_rejected():
    clock = Clock()
    state = ConversationState(entity_clock=clock, entity_ttl_seconds=10)
    item = entity(state.conversation_id, expires_at=NOW + timedelta(days=2))
    assert state.entities.register(item).expires_at == NOW + timedelta(seconds=10)
    clock.advance(10)
    with pytest.raises(ValueError, match="expired"):
        state.entities.register(entity(state.conversation_id))


def test_isolation_and_clear_do_not_touch_other_state():
    clock = Clock()
    a, b = ConversationState(entity_clock=clock), ConversationState(entity_clock=clock)
    x, y = entity(a.conversation_id), entity(b.conversation_id)
    a.entities.register(x)
    b.entities.register(y)
    assert a.entities.get(y.entity_id) is None and b.entities.get(x.entity_id) is None
    with pytest.raises(ValueError, match="another conversation"):
        a.entities.register(y)
    pending = PendingClarification("pause", "pause", "youtube_pause", {}, "target", [], "r", a.conversation_id)
    a.pending_clarification = pending
    filesystem, browser, youtube = a.filesystem_context, a.browser_context, a.youtube
    a.clear_entity_context()
    assert a.entities.get(x.entity_id) is None and b.entities.get(y.entity_id) is not None
    assert a.pending_clarification is pending
    assert (a.filesystem_context, a.browser_context, a.youtube) == (filesystem, browser, youtube)


def test_mutated_input_or_returned_attributes_cannot_change_index():
    state = ConversationState(entity_clock=Clock())
    item = entity(state.conversation_id)
    stored = state.entities.register(item)
    item.attributes["rank"] = 88
    stored.attributes["rank"] = 99
    assert state.entities.get(item.entity_id).attributes["rank"] == 1
    item.attributes["secret"] = "value"
    with pytest.raises(ValidationError):
        state.entities.register(item)
    assert len(state.entities.recent()) == 1


def test_failed_registration_is_atomic_and_bounded():
    state = ConversationState(entity_clock=Clock(), entity_max_count=1)
    item = entity(state.conversation_id)
    state.entities.register(item)
    with pytest.raises(ValueError, match="full"):
        state.entities.register(entity(state.conversation_id))
    assert [x.entity_id for x in state.entities.recent()] == [item.entity_id]
    with pytest.raises(ValueError):
        EntityIndex(state.conversation_id, ttl_seconds=0)


def test_changing_conversation_identity_does_not_expose_previous_index():
    state = ConversationState(entity_clock=Clock())
    state.entities.register(entity(state.conversation_id))
    state.conversation_id = str(uuid4())
    with pytest.raises(ValueError, match="identity changed"):
        _ = state.entities


def test_reference_cannot_bypass_policy():
    state = ConversationState(entity_clock=Clock())
    item = state.entities.register(entity(state.conversation_id, entity_type="file", source_domain="filesystem", external_id="C:/secret.txt"))
    class Delete: name = "delete_file"; risk_level = RiskLevel.HIGH
    assert item.external_id and PolicyEngine().evaluate(Delete()).action is PolicyAction.REQUIRE_CONFIRMATION


def test_conversation_close_clears_and_prevents_reregistration():
    state = ConversationState(entity_clock=Clock())
    item = entity(state.conversation_id)
    index = state.entities
    index.register(item)
    state.close()
    assert index.get(item.entity_id) is None
    with pytest.raises(RuntimeError, match="closed"):
        index.register(entity(state.conversation_id))


def test_equal_timestamps_keep_newest_registration_first():
    state = ConversationState(entity_clock=Clock())
    first, second = entity(state.conversation_id), entity(state.conversation_id)
    state.entities.register(first)
    state.entities.register(second)
    assert [item.entity_id for item in state.entities.recent()] == [second.entity_id, first.entity_id]
