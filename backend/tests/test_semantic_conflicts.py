from app.schema_catalog.service import load_catalog
from app.text_to_sql.requirements import Requirements,semantic_requirement_errors


def req(pop=None,counts=(),existence=(),pct=()):
    return Requirements(outputs=None,simple_metric=None,entity_population=pop,
                        entity_counts=list(counts),entity_existence=list(existence),
                        percentage_outputs=list(pct),instructions=[])


def count(entity,index,distinct=False,component="whole"):
    return dict(entity_id=entity,target="output",output_index=index,distinct=distinct,component=component)


def errs(r,sql):
    return semantic_requirement_errors(r,sql,load_catalog())


def test_filtered_group_and_conditional_counts():
    r=req("active_employee",[count("active_employee",1),count("active_guard",2)])
    sql="SELECT employment_status,COUNT(user_id),COUNT(CASE WHEN role_id=3 THEN user_id END) FROM users WHERE status=1 GROUP BY employment_status"
    assert not errs(r,sql)
    assert errs(r,sql.replace("role_id=3","role_id=2"))
    assert errs(r,sql.replace("WHERE status=1",""))


def test_self_join_population_and_indicator_sum():
    r=req("employee",[count("employee",2),count("active_employee",3)])
    sql="SELECT m.user_id,m.name,COUNT(u.user_id),SUM(CASE WHEN u.status=1 THEN 1 ELSE 0 END) FROM users m JOIN users u ON u.reports_to_user_id=m.user_id GROUP BY m.user_id,m.name"
    assert not errs(r,sql)
    assert errs(r,sql.replace("THEN 1","THEN 2"))


def test_ratio_components_are_separate():
    r=req("role",[count("active_employee",1,component="numerator"),count("employee",1,component="denominator")],pct=[1])
    sql="SELECT r.role_code,ROUND(100.0*SUM(CASE WHEN u.status=1 THEN 1 ELSE 0 END)/NULLIF(COUNT(u.user_id),0),2) FROM roles r LEFT JOIN users u ON u.role_id=r.role_id GROUP BY r.role_id,r.role_code"
    assert not errs(r,sql)
    assert errs(r,sql.replace("u.status=1","u.status=0"))
    assert errs(r,sql.replace("100.0*",""))


def test_fk_identity_without_redundant_join():
    r=req(counts=[count("site",0,True)])
    assert not errs(r,"SELECT COUNT(DISTINCT site_id) FROM attendance_records")
    assert errs(req(counts=[count("guard",0,True)]),"SELECT COUNT(DISTINCT user_id) FROM attendance_records")


def test_conditional_fk_count_requires_all_eligibility():
    r=req(counts=[count("deployed_guard",1,True)])
    sql="SELECT s.shift_id,COUNT(DISTINCT CASE WHEN a.status='deployed' AND u.status=1 AND u.role_id=3 THEN a.user_id END) FROM shifts s LEFT JOIN shift_assignments a ON a.shift_id=s.shift_id LEFT JOIN users u ON u.user_id=a.user_id GROUP BY s.shift_id"
    assert not errs(r,sql)
    assert errs(r,sql.replace(" AND u.role_id=3",""))
    assert errs(r,sql.replace(" AND u.status=1",""))


def test_related_absence_and_no_aggregate_exists():
    r=req("active_guard",existence=[dict(entity_id="deployed_guard",negated=True)])
    sql="SELECT u.user_id FROM users u WHERE u.role_id=3 AND u.status=1 AND NOT EXISTS (SELECT 1 FROM shift_assignments a WHERE a.user_id=u.user_id AND a.status='deployed')"
    assert not errs(r,sql)
    assert errs(r,sql.replace("SELECT 1 FROM","SELECT COUNT(*) FROM"))
    assert errs(r,sql.replace(" AND a.status='deployed'",""))


def test_count_star_many_to_one_not_fanout():
    r=req(counts=[count("pending_leave_request",0)])
    sql="SELECT COUNT(*) FROM leave_requests l JOIN users u ON u.user_id=l.current_approver_user_id WHERE l.status='pending'"
    assert not errs(r,sql)
    assert errs(r,sql.replace("WHERE", "JOIN attendance_records a ON a.user_id=u.user_id WHERE"))


def test_review_conflict_requires_reproved_contract_and_preserves_good_obligations():
    from app.text_to_sql.requirements import validate_reviewed_repair
    import pytest
    catalog=load_catalog()
    original=req("employee",[count("employee",1),count("active_guard",2)])
    sql="SELECT employment_status,COUNT(user_id),COUNT(CASE WHEN role_id=3 THEN user_id END) FROM users WHERE status=1 GROUP BY employment_status"
    revised=req("active_employee",[count("active_employee",1),count("active_guard",2)])
    review=dict(accepted=True,requirements_conflict=True,correction_reason="Explicit employment filter applies to both subgroup counts.",
                revised_requirements=revised.model_dump())
    assert validate_reviewed_repair(review,original,sql,catalog)==revised
    with pytest.raises(ValueError):
        validate_reviewed_repair({"accepted":True},original,sql,catalog)
    with pytest.raises(ValueError):
        validate_reviewed_repair(review,original,sql.replace("role_id=3","role_id=2"),catalog)
    dropped=revised.model_copy(update={"entity_counts":[revised.entity_counts[0]]})
    with pytest.raises(ValueError):
        validate_reviewed_repair({**review,"revised_requirements":dropped.model_dump()},original,sql,catalog)
    assert validate_reviewed_repair(review,None,sql,catalog)==revised


def test_positive_inner_join_existence_and_nullable_counterexample():
    r = req("active_guard", existence=[dict(entity_id="signed_contract", negated=False),
                                      dict(entity_id="approved_leave_request", negated=False)])
    sql = ("SELECT DISTINCT u.user_id,u.name FROM users u "
           "JOIN people_contracts c ON c.user_id=u.user_id "
           "JOIN leave_requests l ON l.user_id=u.user_id "
           "WHERE u.role_id=3 AND u.status=1 AND c.status='signed' AND l.status='approved'")
    assert not errs(r, sql)
    assert errs(r, sql.replace("AND l.status='approved'", ""))
    nullable = sql.replace("JOIN leave_requests", "LEFT JOIN leave_requests").replace(" AND l.status='approved'", "").replace("l.user_id=u.user_id", "l.user_id=u.user_id AND l.status='approved'")
    assert errs(r, nullable)


def test_case_percentage_with_zero_fallback():
    r = req(pct=[0])
    sql = ("SELECT CASE WHEN COUNT(*)=0 THEN 0 ELSE "
           "100.0*SUM(CASE WHEN status=1 THEN 1 ELSE 0 END)/COUNT(*) END FROM users")
    assert not errs(r, sql)
    assert errs(r, sql.replace("100.0*", ""))
    assert errs(r, sql.replace("THEN 0 ELSE", "THEN 55 ELSE"))


def test_independent_reconciliation_requires_explicit_proof():
    import json
    import pytest
    from app.text_to_sql.recovery import reconcile_requirements
    from app.llm.structured import DecisionFailure
    sql = "SELECT user_id FROM users WHERE status=1"
    old = req("employee")
    revised = req("active_employee")
    response = dict(accepted=True, requirements_conflict=True, correction_reason="The request restricts employed users.",
                    revised_requirements=revised.model_dump(exclude={"guard_counts","guard_population"}))
    def call(messages):
        return {"choices": [{"message": {"content": json.dumps(response)}}]}
    kwargs = dict(call=call, question="List employed users", context={}, sql=sql,
                  schema="users(user_id,status)", definitions=[], previous=old,
                  codes=["entity_population_unproved"], catalog=load_catalog(), locked_metric=None)
    assert reconcile_requirements(**kwargs)[0] == revised
    response["accepted"] = False
    with pytest.raises(DecisionFailure):
        reconcile_requirements(**kwargs)


def test_explicit_root_filter_contextualizes_registered_entity():
    r=req("employee",[count("employee",1),count("guard",2)])
    r=Requirements.model_validate({**r.model_dump(),"physical_predicates":[
        {"table":"users","column":"status","operator":"eq","value":1}]})
    sql="SELECT employment_status,COUNT(user_id),COUNT(CASE WHEN role_id=3 THEN user_id END) FROM users WHERE status=1 GROUP BY employment_status"
    assert not errs(r,sql)
    assert errs(r,sql.replace("status=1","status=0"))
    assert errs(r,sql.replace("role_id=3","role_id=2"))
    assert errs(r,sql.replace(" WHERE status=1",""))
    unrestricted=r.model_copy(update={"physical_predicates":[]})
    assert errs(unrestricted,sql)
    nested=sql.replace("COUNT(user_id)","(SELECT COUNT(*) FROM users WHERE status=1)")
    assert errs(r,nested)


def test_reconciliation_retry_gets_specific_proof_feedback():
    import json
    from app.text_to_sql.recovery import reconcile_requirements
    old = req("employee")
    sql = "SELECT user_id FROM users WHERE status=1"
    replies = iter([req("former_employee"),req("active_employee")])
    prompts=[]
    def call(messages):
        prompts.append(messages)
        reply=dict(accepted=True,requirements_conflict=True,correction_reason="Correct the employment scope",
                   revised_requirements=next(replies).model_dump(exclude={"guard_counts","guard_population"}))
        return {"choices":[{"message":{"content":json.dumps(reply)}}]}
    result,_=reconcile_requirements(call=call, question="List employed users",context={},sql=sql,
        schema="users(user_id,status)",definitions=[],previous=old,codes=["entity_population_unproved"],
        catalog=load_catalog(),locked_metric=None)
    assert result.entity_population=="active_employee"
    assert len(prompts)==2
    assert "replacement_contract_unproved" in prompts[1][0]["content"]
    assert "entity_population_unproved" in prompts[1][0]["content"]
