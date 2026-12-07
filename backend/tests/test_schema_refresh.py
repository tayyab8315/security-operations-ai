import copy
import json
import pytest
from app.schema_catalog.change_tracking import schema_diff
from app.schema_catalog.intelligence import generate_review_draft


def catalog():
    return {"tables":[{"name":"widgets","columns":[{"name":"id","type":"int(11)","nullable":False}],
                       "primary_key":["id"], "indexes":[{"columns":["id"],"unique":True}]}]}


def test_detect_types_columns_and_new_tables_without_grants():
    before = catalog()
    after = copy.deepcopy(before)
    after["tables"][0]["columns"][0]["type"] = "BIGINT(20)"
    after["tables"][0]["columns"].append({"name":"price","type":"decimal(10,2)"})
    after["tables"].append({"name":"events","columns":[{"name":"id","type":"INT"}]})
    result = schema_diff(before,after)
    assert result["state"] == "review_required"
    assert result["added_tables"] == ["events"]
    assert result["changed_tables"]["widgets"]["modified_columns"] == ["id"]
    assert result["changed_tables"]["widgets"]["added_columns"] == ["price"]
    assert result["activation_allowed"] is False


def test_ignores_normalized_type_spelling_and_redundant_primary_index():
    before = catalog()
    after = copy.deepcopy(before)
    after["tables"][0]["columns"][0]["type"] = "INTEGER(11)"
    after["tables"][0]["indexes"] = []
    assert schema_diff(before,after)["state"] == "unchanged"


def test_incremental_only_sends_new_or_changed_visible_tables():
    before = catalog()
    after = copy.deepcopy(before)
    after["tables"].append({"name":"events","columns":[{"name":"id","type":"INT"}]})
    scope = {"widgets":{"id"},"events":{"id"}}
    calls = []
    def call(messages):
        batch = json.loads(messages[-1]["content"])
        calls.append(set(batch))
        meanings = {name:{"business_meaning":"Proposed meaning","row_grain":"One row",
            "column_meanings":{c:"Proposed column" for c in item["columns"]},
            "synonyms":[],"review_questions":["Confirm meaning?"]} for name,item in batch.items()}
        return {"choices":[{"message":{"content":json.dumps({"tables":meanings})}}]}
    old = generate_review_draft(before,approved_columns=scope,call=call)
    new = generate_review_draft(after,approved_columns=scope,call=call,previous_data=before,previous_draft=old)
    assert calls == [{"widgets"},{"events"}]
    assert new["state"] == "unconfirmed" and new["reused_proposal_count"] == 1
    assert new["generated_proposal_count"] == 1
    with pytest.raises(ValueError):
        generate_review_draft(after,approved_columns={"events":{"id"}},call=call,
                              previous_data=before,previous_draft=old)
