"""Generic count/population/existence scope regressions."""
from app.schema_catalog.service import load_catalog
from app.text_to_sql.requirements import Requirements, semantic_requirement_errors


def req(**kwargs):
    return Requirements(outputs=None,simple_metric=None,percentage_outputs=[],instructions=[],**kwargs)


def errors(r,sql):
    return semantic_requirement_errors(r,sql,load_catalog())


def test_count_related_records_not_root_people():
    r=req(entity_population="active_guard",entity_counts=[
        {"entity_id":"assignment","target":"output","output_index":1,"distinct":False},
        {"entity_id":"shift","target":"output","output_index":2,"distinct":True}])
    sql=("SELECT u.user_id,(SELECT COUNT(*) FROM shift_assignments a WHERE a.user_id=u.user_id),"
         "(SELECT COUNT(DISTINCT s.shift_id) FROM shift_assignments a JOIN shifts s ON s.shift_id=a.shift_id WHERE a.user_id=u.user_id) "
         "FROM users u WHERE u.role_id=3 AND u.status=1")
    assert not errors(r,sql)
    assert errors(r,sql.replace("u.role_id=3 AND ",""))


def test_count_eligible_key_through_nullable_child_chain():
    r=req(entity_counts=[{"entity_id":"deployed_guard","target":"output","output_index":1,"distinct":True}])
    sql=("SELECT s.shift_id,COUNT(DISTINCT u.user_id) FROM shifts s "
         "LEFT JOIN shift_assignments a ON a.shift_id=s.shift_id AND a.status='deployed' "
         "LEFT JOIN users u ON u.user_id=a.user_id AND u.role_id=3 AND u.status=1 GROUP BY s.shift_id")
    assert not errors(r,sql)
    assert errors(r,sql.replace(" AND a.status='deployed'",""))
    assert errors(r,sql.replace("COUNT(DISTINCT u.user_id)","COUNT(DISTINCT a.user_id)"))
    assert errors(r,sql.replace(" AND u.role_id=3",""))


def test_negated_existence_requires_eligible_entity():
    r=req(entity_existence=[{"entity_id":"deployed_guard","negated":True}])
    sql=("SELECT s.shift_id FROM shifts s WHERE NOT EXISTS "
         "(SELECT 1 FROM shift_assignments a JOIN users u ON u.user_id=a.user_id "
         "WHERE a.shift_id=s.shift_id AND a.status='deployed' AND u.role_id=3 AND u.status=1)")
    assert not errors(r,sql)
    assert errors(r,sql.replace(" AND u.role_id=3",""))
    assert errors(r,sql.replace("NOT EXISTS","EXISTS"))
    assert errors(r,sql.replace("a.shift_id=s.shift_id AND ",""))


def test_active_shift_population_metadata():
    r=req(entity_population="active_shift")
    assert not errors(r,"SELECT shift_id FROM shifts WHERE status=1")
    assert errors(r,"SELECT shift_id FROM shifts WHERE status=0")


def test_scalar_population_cannot_silently_narrow_to_registered_subtype():
    r=req(entity_population="active_employee",entity_counts=[
        {"entity_id":"active_employee","target":"output","output_index":0,"distinct":False}],
        physical_predicates=[{"table":"users","column":"gender","operator":"eq","value":"male"}])
    good="SELECT COUNT(*) FROM users WHERE status=1 AND gender='male'"
    assert not errors(r,good)
    assert "unrequested_population_restriction" in errors(r,good+" AND role_id=3")
    permitted=r.model_copy(update={"physical_predicates":[*r.physical_predicates,
        type(r.physical_predicates[0])(table="users",column="role_id",operator="eq",value=3)]})
    assert not errors(permitted,good+" AND role_id=3")
    assert "unrequested_population_restriction" in errors(permitted,good+" AND role_id=3 AND role_id=2")


def test_scalar_population_subtype_guard_is_domain_independent():
    from app.company.entity_rules import EntityRule
    from app.schema_catalog.service import Catalog,TableInfo,ColumnInfo
    table=TableInfo(name="devices",primary_key=["id"],
        columns=[ColumnInfo(name=c,type="INT") for c in ("id","enabled","category")])
    catalog=Catalog(tables={"devices":table})
    rules={"enabled_device":EntityRule(description="Enabled devices",table="devices",key="id",filters={"enabled":1}),
           "enabled_sensor":EntityRule(description="Enabled sensors",table="devices",key="id",filters={"enabled":1,"category":2})}
    r=req(entity_counts=[{"entity_id":"enabled_device","target":"output","output_index":0,"distinct":False}])
    good="SELECT COUNT(*) FROM devices WHERE enabled=1"
    assert not semantic_requirement_errors(r,good,catalog,entity_rules=rules)
    assert "unrequested_population_restriction" in semantic_requirement_errors(r,good+" AND category=2",catalog,entity_rules=rules)
