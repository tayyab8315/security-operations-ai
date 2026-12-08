"""Offline regressions for independent, scoped semantic obligations."""
import pytest
from app.schema_catalog.service import load_catalog
from app.text_to_sql.requirements import Requirements, semantic_requirement_errors


def req(outputs=None, guards=None, percentages=None, population=None):
    return Requirements(outputs=outputs, simple_metric=None, guard_counts=guards or [],
                        guard_population=population, percentage_outputs=percentages or [], instructions=[])


def guard(index=0, *, employment="any", deployed=False, target="output"):
    return {"target": target, "output_index": index, "employment": employment,
            "deployed": deployed, "distinct": True}


def errors(requirements, sql):
    return semantic_requirement_errors(requirements, sql, load_catalog())


def test_extra_projection_rejected_independent_of_candidate_plan():
    r = req(["user ID", "name", "clocked minutes"])
    good = ("SELECT u.user_id,u.name,SUM(TIMESTAMPDIFF(MINUTE,a.clock_in_at,a.clock_out_at)) "
            "FROM users u JOIN attendance_records a ON a.user_id=u.user_id GROUP BY u.user_id,u.name")
    assert not errors(r, good)
    assert "explicit_projection_mismatch" in errors(r, good.replace("FROM users", ",COUNT(*) FROM users"))


def test_percentage_not_ratio():
    r = req(["role", "percentage"], percentages=[1])
    ratio = ("SELECT r.role_code,ROUND((SELECT AVG(u.status) FROM users u WHERE u.role_id=r.role_id),2) "
             "FROM roles r")
    correct = ("SELECT r.role_code,ROUND(100.0*COUNT(CASE WHEN u.status=1 THEN 1 END)/"
               "NULLIF(COUNT(u.user_id),0),2) FROM roles r LEFT JOIN users u ON u.role_id=r.role_id "
               "GROUP BY r.role_id,r.role_code")
    assert "percentage_scale_unproved_output_2" in errors(r, ratio)
    assert not errors(r, correct)


def test_guard_count_is_not_all_attendance_users():
    r = req(["shift ID", "name", "attendance count", "distinct guards"], guards=[guard(3)])
    bad = ("SELECT s.shift_id,s.name,(SELECT COUNT(*) FROM attendance_records a WHERE a.shift_id=s.shift_id),"
           "(SELECT COUNT(DISTINCT a.user_id) FROM attendance_records a WHERE a.shift_id=s.shift_id) FROM shifts s")
    good = bad.replace("COUNT(DISTINCT a.user_id) FROM attendance_records a WHERE a.shift_id=s.shift_id",
                       "COUNT(DISTINCT u.user_id) FROM attendance_records a JOIN users u ON u.user_id=a.user_id "
                       "WHERE a.shift_id=s.shift_id AND u.role_id=3")
    assert "guard_count_eligibility_unproved_4" in errors(r, bad)
    assert not errors(r, good)
    assert errors(r, good.replace("u.role_id=3", "u.role_id=3 OR u.status=1"))
    assert errors(r, good.replace("u.role_id=3", "u.role_id=3 AND u.status=1"))


def test_guard_vacancy_count_in_derived_projection():
    r = req(["shift ID", "name", "vacancy"], guards=[guard(2, employment="employed", deployed=True)])
    bad = ("SELECT s.shift_id,s.name,s.required_headcount-COALESCE(d.n,0) FROM shifts s "
           "LEFT JOIN (SELECT a.shift_id,COUNT(DISTINCT a.user_id) n FROM shift_assignments a "
           "JOIN users u ON u.user_id=a.user_id WHERE a.status='deployed' AND u.status=1 GROUP BY a.shift_id) d "
           "ON d.shift_id=s.shift_id WHERE s.required_headcount>COALESCE(d.n,0)")
    assert "guard_count_eligibility_unproved_3" in errors(r, bad)
    assert not errors(r, bad.replace("u.status=1", "u.status=1 AND u.role_id=3"))


def test_guard_count_in_row_filter():
    r = req(["shift count"], guards=[guard(None, employment="employed", deployed=True, target="row_filter")])
    bad = ("SELECT COUNT(*) FROM shifts s WHERE s.required_headcount > "
           "(SELECT COUNT(DISTINCT a.user_id) FROM shift_assignments a JOIN users u ON u.user_id=a.user_id "
           "WHERE a.shift_id=s.shift_id AND a.status='deployed' AND u.status=1)")
    assert "guard_count_eligibility_unproved_filter" in errors(r, bad)
    assert not errors(r, bad.replace("u.status=1", "u.status=1 AND u.role_id=3"))


def test_filtered_outer_join_must_count_eligible_key():
    r = req(["shift ID", "guard count"], guards=[guard(1)])
    bad = ("SELECT s.shift_id,COUNT(DISTINCT a.user_id) FROM shifts s "
           "LEFT JOIN attendance_records a ON a.shift_id=s.shift_id "
           "LEFT JOIN users u ON u.user_id=a.user_id AND u.role_id=3 GROUP BY s.shift_id")
    assert errors(r, bad)
    assert not errors(r, bad.replace("COUNT(DISTINCT a.user_id)", "COUNT(DISTINCT u.user_id)"))


def test_unrelated_filter_does_not_establish_eligibility():
    r = req(["shift ID", "guard count"], guards=[guard(1)])
    sql = ("SELECT s.shift_id,(SELECT COUNT(DISTINCT a.user_id) FROM attendance_records a WHERE a.shift_id=s.shift_id) "
           "FROM shifts s WHERE EXISTS (SELECT 1 FROM users u WHERE u.role_id=3)")
    assert errors(r, sql)


def test_root_population_rule():
    r = req(["ID", "name"], population="employed")
    assert errors(r, "SELECT user_id,name FROM users WHERE status=1")
    assert not errors(r, "SELECT user_id,name FROM users WHERE status=1 AND role_id=3")


def test_malformed_requirements_rejected():
    with pytest.raises(ValueError):
        req(["only count"], guards=[guard(2)])


def test_percentage_scale_must_not_be_in_denominator():
    r = req(["percentage"], percentages=[0])
    assert errors(r, "SELECT COUNT(*)/(100.0*COUNT(user_id)) FROM users")
    assert errors(r, "SELECT (100.0*COUNT(*))/(100.0*COUNT(user_id)) FROM users")
    assert not errors(r, "SELECT ROUND(COUNT(*)/NULLIF(COUNT(user_id),0)*100.0,2) FROM users")


def test_conditional_count_on_nullable_eligible_users():
    r = req(["role", "guard count"], guards=[{
        "target": "output", "output_index": 1, "employment": "employed",
        "deployed": False, "distinct": False}])
    sql = ("SELECT r.role_code,COUNT(CASE WHEN u.role_id=3 AND u.status=1 THEN 1 END) "
           "FROM roles r LEFT JOIN users u ON u.role_id=r.role_id GROUP BY r.role_id,r.role_code")
    assert not errors(r, sql)
    assert errors(r, sql.replace("THEN 1 END", "THEN 1 ELSE 0 END"))


def test_unrestricted_entity_count_does_not_inherit_employment_filter():
    from app.text_to_sql.requirements import Requirements, semantic_requirement_errors
    from app.schema_catalog.service import load_catalog
    r=Requirements(outputs=["total guards"],simple_metric=None,entity_population="guard",
                   entity_counts=[{"entity_id":"guard","target":"output","output_index":0,"distinct":False}],
                   percentage_outputs=[],instructions=[])
    catalog=load_catalog()
    assert not semantic_requirement_errors(r,"SELECT COUNT(*) FROM users WHERE role_id=3",catalog)
    assert semantic_requirement_errors(r,"SELECT COUNT(*) FROM users WHERE role_id=3 AND status=1",catalog)
    assert semantic_requirement_errors(r,"SELECT COUNT(*) FROM users WHERE status=1",catalog)


def test_generic_root_population_does_not_inherit_subtype_filters():
    from app.company.entity_rules import EntityRule
    from app.schema_catalog.service import catalog_from_data
    catalog = catalog_from_data({"tables": [
        {"name": "widgets", "primary_key": ["id"], "columns": [
            {"name": "id"}, {"name": "enabled"}, {"name": "category"}, {"name": "label"}]},
    ]})
    rules = {
        "enabled_widget": EntityRule(description="Enabled widget", table="widgets", key="id",
                                     filters={"enabled": 1}),
        "special_widget": EntityRule(description="Special enabled widget", table="widgets", key="id",
                                     filters={"enabled": 1, "category": 7}),
    }
    r = Requirements(outputs=None, simple_metric=None, entity_population="enabled_widget",
                     percentage_outputs=[], instructions=[])
    def check(sql, contract=r):
        return semantic_requirement_errors(contract, sql, catalog, entity_rules=rules)
    code = "unrequested_population_restriction"
    good = "SELECT id,label FROM widgets WHERE enabled=1"
    assert not check(good)
    assert code in check(good + " AND category=7")
    assert code in check(good + " AND (category=7 OR category=8)")
    assert not check(good + " AND label='example'")  # not a known subtype discriminator
    assert not check("SELECT category,COUNT(*) FROM widgets WHERE enabled=1 GROUP BY category")
    assert code in check("SELECT category,COUNT(*) FROM widgets WHERE enabled=1 AND category=7 GROUP BY category")
    assert not check("SELECT COUNT(CASE WHEN category=7 THEN 1 END) FROM widgets WHERE enabled=1")
    from app.text_to_sql.physical_requirements import PhysicalPredicate
    explicit = r.model_copy(update={"physical_predicates": [
        PhysicalPredicate(
            table="widgets", column="category", operator="eq", value=7)]})
    assert not check(good + " AND category=7", explicit)
    assert code in check(good + " AND category=7 AND category>5", explicit)


def test_derived_root_population_cannot_hide_subtype_filter():
    r = Requirements(outputs=None, simple_metric=None, entity_population="active_employee",
                     percentage_outputs=[], instructions=[])
    good = ("SELECT d.user_id,d.name FROM (SELECT user_id,name,role_id FROM users "
            "WHERE status=1) d")
    assert not errors(r, good)
    assert "unrequested_population_restriction" in errors(r, good.replace("status=1", "status=1 AND role_id=3"))
    assert "unrequested_population_restriction" in errors(r, good + " WHERE d.role_id=3")
