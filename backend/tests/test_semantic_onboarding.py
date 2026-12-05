import json
import pytest
from app.onboarding.discovery import draft_profile
from app.onboarding.semantic_discovery import generate_proposal, structural_input, digest
from app.onboarding.review import Review, build_reviewed_candidate
from app.company.registry import validate_runtime, CompanyProfile


def schema():
    return {"state":"draft","database":"demo","tables":[
        {"name":"machines","primary_key":["id"],"foreign_keys":[],
         "columns":[{"name":"id","type":"INT"},{"name":"state","type":"VARCHAR(20)"},
                    {"name":"api_key","type":"VARCHAR(200)","comment":"DO NOT EXPORT","default":"SECRET_VALUE"}]},
        {"name":"api_tokens","primary_key":["id"],"columns":[{"name":"id","type":"INT"}]}
    ]}


def proposal():
    return {"business_domains":["manufacturing"],"entities":{"machine":{
        "rule":{"description":"Machine","table":"machines","key":"id"},
        "rationale":"Single primary key","review_question":"Confirm machine identity?"}},
        "metric_entities":{"machine_count":"machine"},"review_questions":["Confirm state codes."]}


def test_provider_input_whitelists_structural_metadata():
    data = schema()
    assert list(structural_input(data)) == ["machines"]
    calls=[]
    def call(messages):
        calls.append(messages)
        assert "api_key" not in messages[-1]["content"]
        assert "SECRET_VALUE" not in messages[-1]["content"]
        return {"choices":[{"message":{"content":json.dumps(proposal())}}]}
    assert generate_proposal(data,call=call).metric_entities == {"machine_count":"machine"}
    assert len(calls)==1


def test_invalid_proposal_cannot_invent_columns_or_permissions():
    from app.llm.structured import DecisionFailure
    p=proposal()
    p["entities"]["machine"]["rule"]["filters"]={"api_key":"x"}
    with pytest.raises(DecisionFailure):
        generate_proposal(schema(),call=lambda _:{"choices":[{"message":{"content":json.dumps(p)}}]})
    p=proposal()
    p["role_table_groups"]={"admin":"ALL"}
    with pytest.raises(DecisionFailure):
        generate_proposal(schema(),call=lambda _:{"choices":[{"message":{"content":json.dumps(p)}}]})


def reviewed(tmp_path):
    data=schema()
    raw=json.dumps(data).encode()
    profile=draft_profile("factory_demo","Factory","manufacturing",tmp_path/"catalog.json")
    review=Review(catalog_sha256=digest(raw),reviewer="operator",
        business_meanings_confirmed=True,permissions_confirmed=True,identity_mapping_confirmed=True,
        business_domains=["manufacturing"],entity_rules={"machine":{
            "description":"Machine","table":"machines","key":"id"}},
        metric_entities={"machine_count":"machine"},column_grants={"admin":{"machines":["id","state"]}})
    return profile,raw,data,review


def test_review_binds_catalog_and_never_activates(tmp_path):
    profile,raw,data,review=reviewed(tmp_path)
    result=build_reviewed_candidate(profile,raw,data,review)
    assert result["state"]=="reviewed_inactive"
    assert result["profile"]["metrics"]["machine_count"]["root"]=="machines"
    with pytest.raises(ValueError):
        validate_runtime(CompanyProfile.model_validate(result["profile"]))
    with pytest.raises(ValueError):
        build_reviewed_candidate(profile,raw+b" ",data,review)


def test_review_rejects_secret_grants_and_unmapped_row_scope(tmp_path):
    profile,raw,data,review=reviewed(tmp_path)
    with pytest.raises(ValueError):
        build_reviewed_candidate(profile,raw,data,review.model_copy(update={
            "column_grants":{"admin":{"machines":["id","api_key"]}}}))
    with pytest.raises(ValueError):
        build_reviewed_candidate(profile,raw,data,review.model_copy(update={
            "row_policies":{"guard":{"machines":"id"}}}))
