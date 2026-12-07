import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.models import SemanticTableRevision
from app.schema_catalog.intelligence import structural_inventory
from app.semantic_layer.table_registry import ReviewInput, active_meanings, binding, digest, publish, rollback


@pytest.fixture
def registry():
    inv = structural_inventory({"tables": [{"name": "widgets", "columns": [
        {"name": "id", "type": "INT"}, {"name": "secret", "type": "TEXT"}],
        "primary_key": ["id"]}]})
    expected, visible = binding("company_a", 1, inv, {"widgets": {"id", "secret"}})
    meaning = {"business_meaning": "Widgets", "row_grain": "One widget record",
               "column_meanings": {"id": "Identifier"}, "synonyms": [],
               "review_questions": ["Confirm grain?"]}
    draft = {"state": "unconfirmed", "company_id": "company_a",
             "profile_version": 1, "schema_digest": expected["schema_digest"], "scope_digest": expected["scope_digest"],
             "tables": {"widgets": {"state": "pending_review", "proposal": meaning}}}
    review = ReviewInput(company_id="company_a", profile_version=1,
        schema_digest=expected["schema_digest"], scope_digest=expected["scope_digest"], proposal_digest=digest(draft),
        expected_revision=0, confirmed=True, tables={"widgets": meaning})
    engine = create_engine("sqlite://")
    SemanticTableRevision.__table__.create(engine)
    with Session(engine) as session:
        yield session, expected, visible, draft, review
    engine.dispose()


def test_publish_and_rollback_append_snapshots(registry):
    db, expected, visible, draft, review = registry
    assert active_meanings(db, expected) == {}
    one = publish(db, review, draft, expected, visible, actor="operator")
    db.commit()
    assert one.revision == 1
    assert "review_questions" not in active_meanings(db, expected)["widgets"]
    edited = review.model_copy(deep=True, update={"expected_revision": 1})
    edited.tables["widgets"].business_meaning = "Revised widgets"
    two = publish(db, edited, draft, expected, visible, actor="operator")
    db.commit()
    assert two.revision == 2
    assert active_meanings(db, expected)["widgets"]["business_meaning"] == "Revised widgets"
    three = rollback(db, expected, visible, revision=1, expected_revision=2, actor="operator")
    db.commit()
    assert three.revision == 3 and three.rollback_from == 1
    assert active_meanings(db, expected)["widgets"]["business_meaning"] == "Widgets"
    assert one.tables["widgets"]["business_meaning"] == "Widgets"


def test_reject_stale_unconfirmed_or_unauthorized_reviews(registry):
    db, expected, visible, draft, review = registry
    for bad in (review.model_copy(update={"confirmed": False}),
                review.model_copy(update={"proposal_digest": "wrong"}),
                review.model_copy(update={"scope_digest": "wrong"}),
                review.model_copy(update={"expected_revision": 2})):
        with pytest.raises(ValueError):
            publish(db, bad, draft, expected, visible, actor="operator")
    bad = review.model_copy(deep=True)
    bad.tables["widgets"].column_meanings["secret"] = "secret data"
    with pytest.raises(ValueError):
        publish(db, bad, draft, expected, visible, actor="operator")
    publish(db, review, draft, expected, visible, actor="operator")
    db.commit()
    for key in ("scope_digest", "schema_digest", "company_id", "profile_version"):
        changed = {**expected, key: "different"}
        assert active_meanings(db, changed) == {}
        with pytest.raises(ValueError):
            rollback(db, changed, visible, revision=1, expected_revision=1, actor="operator")
    with pytest.raises(ValueError):
        publish(db, review, draft, expected, visible, actor="operator")
