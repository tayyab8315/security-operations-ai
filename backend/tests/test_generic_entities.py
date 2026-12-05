"""Second-domain fixture tests, no live database or external model."""
import sqlite3
import pytest
from app.company.entity_rules import EntityRule, check_rule_catalog
from app.schema_catalog.service import Catalog, TableInfo, ColumnInfo
from app.text_to_sql.requirements import Requirements, semantic_requirement_errors, check_registered_requirements
from app.text_to_sql.symbolic import compile_contract, UnsupportedContract


def fixture():
    machine = TableInfo(name="machines", primary_key=["machine_id"],
        columns=[ColumnInfo(name=n, type="VARCHAR") for n in ("machine_id","state","name")])
    line = TableInfo(name="production_lines", primary_key=["line_id"],
        columns=[ColumnInfo(name="line_id", type="INT")])
    event = TableInfo(name="machine_events", primary_key=["event_id"],
        columns=[ColumnInfo(name=n,type="INT") for n in ("event_id","machine_ref","line_id")])
    fk1 = {"column":"machine_ref","referenced_table":"machines","referenced_column":"machine_id"}
    fk2 = {"column":"line_id","referenced_table":"production_lines","referenced_column":"line_id"}
    event.foreign_keys = [fk1,fk2]
    event.foreign_key_groups = [[fk1],[fk2]]
    catalog = Catalog(tables={t.name:t for t in (machine,line,event)})
    rules = {"running_machine":EntityRule(description="Running machine",table="machines",
        key="machine_id",filters={"state":"RUNNING"})}
    # Explicit isolated authorization view. Production still applies the
    # existing role/column validator; this fixture does not change policies.
    view = {t.name:{"columns":[{"name":c.name,"type":c.type} for c in t.columns]} for t in catalog.tables.values()}
    return catalog, rules, view


def requirements():
    return Requirements(outputs=["line","running machines"],simple_metric=None,
        entity_counts=[{"entity_id":"running_machine","target":"output","output_index":1,"distinct":True}],
        percentage_outputs=[],instructions=[])


def test_unrelated_domain_compiles_and_enforces_entity():
    catalog,rules,view = fixture()
    contract = {"root":"production_lines","mode":"root_rows","outputs":[
        {"alias":"line","operation":"column","column":{"name":"line_id"}},
        {"alias":"running","operation":"count","distinct":True,"column":{"name":"machine_id","step":2},
         "relation":{"steps":[
             {"table":"machine_events","foreign_key_side":"next","foreign_key_columns":["line_id"]},
             {"table":"machines","foreign_key_side":"previous","foreign_key_columns":["machine_ref"],"entity_id":"running_machine"}]}}]}
    sql = compile_contract(contract,catalog,view,entity_rules=rules).sql
    r = requirements()
    assert not semantic_requirement_errors(r,sql,catalog,entity_rules=rules)
    assert semantic_requirement_errors(r,sql.replace(" AND p2.state = 'RUNNING'",""),catalog,entity_rules=rules)
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
        CREATE TABLE production_lines(line_id INTEGER PRIMARY KEY);
        CREATE TABLE machines(machine_id INTEGER PRIMARY KEY,state TEXT,name TEXT);
        CREATE TABLE machine_events(event_id INTEGER PRIMARY KEY,machine_ref INTEGER,line_id INTEGER);
        INSERT INTO production_lines VALUES (1),(2);
        INSERT INTO machines VALUES (1,'RUNNING','A'),(2,'STOPPED','B');
        INSERT INTO machine_events VALUES (1,1,1),(2,1,1),(3,2,1),(4,2,2);
        """)
        assert sorted(db.execute(sql).fetchall()) == [(1,1),(2,0)]
        db.execute("UPDATE machines SET state='RUNNING' WHERE machine_id=2")
        assert sorted(db.execute(sql).fetchall()) == [(1,2),(2,1)]


def test_eligible_foreign_key_and_nullable_join():
    catalog,rules,_ = fixture()
    r = requirements()
    good = ("SELECT e.line_id,COUNT(DISTINCT e.machine_ref) FROM machine_events e "
            "JOIN machines m ON m.machine_id=e.machine_ref AND m.state='RUNNING' GROUP BY e.line_id")
    assert not semantic_requirement_errors(r,good,catalog,entity_rules=rules)
    assert semantic_requirement_errors(r,good.replace("JOIN machines","LEFT JOIN machines"),catalog,entity_rules=rules)
    assert not semantic_requirement_errors(r,good.replace("JOIN machines","LEFT JOIN machines").replace("COUNT(DISTINCT e.machine_ref)","COUNT(DISTINCT m.machine_id)"),catalog,entity_rules=rules)


def test_unregistered_and_mismatched_rules_are_rejected():
    catalog,rules,view = fixture()
    with pytest.raises(ValueError):
        check_registered_requirements(requirements(),{})
    with pytest.raises(ValueError):
        check_rule_catalog(EntityRule(description="bad",table="machines",key="state"),catalog)
    with pytest.raises(UnsupportedContract):
        compile_contract({"root":"production_lines","entity_id":"running_machine","mode":"root_rows",
                          "outputs":[{"alias":"line","operation":"column","column":{"name":"line_id"}}]},
                         catalog,view,entity_rules=rules)


def test_missing_relation_cannot_be_proven_by_nullable_join():
    catalog,rules,_ = fixture()
    rule = EntityRule(description="Machine with events",table="machines",key="machine_id",
                     related={"table":"machine_events","foreign_key":"machine_ref"})
    rules = {"event_machine":rule}
    r = Requirements(outputs=["n"],simple_metric=None,entity_counts=[
        {"entity_id":"event_machine","target":"output","output_index":0,"distinct":True}],
        percentage_outputs=[],instructions=[])
    bad = "SELECT COUNT(DISTINCT m.machine_id) FROM machines m LEFT JOIN machine_events e ON e.machine_ref=m.machine_id"
    assert semantic_requirement_errors(r,bad,catalog,entity_rules=rules)
    assert not semantic_requirement_errors(r,bad.replace("LEFT JOIN","JOIN"),catalog,entity_rules=rules)


def test_generic_scalar_metric_and_exact_predicates():
    from app.text_to_sql.symbolic import compile_confirmed_metric
    from app.text_to_sql.correctness import semantic_count_errors
    catalog,rules,view = fixture()
    mapping = {"running_count":"running_machine"}
    sql = compile_confirmed_metric("running_count",catalog,view,entity_rules=rules,metric_entities=mapping).sql
    def errors(candidate):
        return semantic_count_errors("running_count",candidate,entity_rules=rules,metric_entities=mapping)
    assert not errors(sql)
    assert errors(sql.replace(" WHERE u.state = 'RUNNING'",""))
    assert errors(sql + " AND u.name = 'A'")
    assert errors(sql.replace("'RUNNING'","'STOPPED'"))


def test_generic_related_scalar_count():
    from app.text_to_sql.symbolic import compile_confirmed_metric
    from app.text_to_sql.correctness import semantic_count_errors
    catalog,rules,view = fixture()
    rules = {"event_machine":EntityRule(description="Machine with event",table="machines",key="machine_id",
             related={"table":"machine_events","foreign_key":"machine_ref"})}
    mapping = {"event_machine_count":"event_machine"}
    sql = compile_confirmed_metric("event_machine_count",catalog,view,entity_rules=rules,metric_entities=mapping).sql
    assert not semantic_count_errors("event_machine_count",sql,entity_rules=rules,metric_entities=mapping)
    assert semantic_count_errors("event_machine_count",sql.replace(" JOIN "," LEFT JOIN "),entity_rules=rules,metric_entities=mapping)
    assert semantic_count_errors("event_machine_count",sql.replace("sa.machine_ref","sa.event_id"),entity_rules=rules,metric_entities=mapping)
