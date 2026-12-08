from app.schema_catalog.service import catalog_from_data
from app.text_to_sql.requirements import qualified_tree, Requirements, semantic_requirement_errors
from app.text_to_sql.grain import at_most_one, sibling_fanout_errors
from sqlglot.optimizer.scope import traverse_scope


def fixture():
    return catalog_from_data({"tables":[
        {"name":"parents","primary_key":["id"],"columns":[{"name":"id"}]},
        *[{"name":name,"primary_key":["id"],"columns":[{"name":"id"},{"name":"parent_id"},{"name":"amount"}],
           "foreign_keys":[{"columns":[{"column":"parent_id","referenced_table":"parents","referenced_column":"id"}]}]}
          for name in ("left_items","right_items")]]})


def test_sibling_measures_and_distinct_counts():
    cat = fixture()
    bad = "SELECT p.id,SUM(l.amount),COUNT(r.id) FROM parents p LEFT JOIN left_items l ON l.parent_id=p.id LEFT JOIN right_items r ON r.parent_id=p.id GROUP BY p.id"
    assert sibling_fanout_errors(qualified_tree(bad,cat),cat)
    good = bad.replace("SUM(l.amount)","COUNT(DISTINCT l.id)").replace("COUNT(r.id)","COUNT(DISTINCT r.id)")
    assert not sibling_fanout_errors(qualified_tree(good,cat),cat)


def test_grouped_cte_key_proves_single_match_not_raw_child():
    cat = fixture()
    good = "WITH totals AS (SELECT parent_id,SUM(amount) n FROM left_items GROUP BY parent_id) SELECT p.id,t.n FROM parents p LEFT JOIN totals t ON p.id=t.parent_id"
    bad = good.replace("SUM(amount) n","amount n").replace(" GROUP BY parent_id","")
    assert at_most_one(list(traverse_scope(qualified_tree(good,cat)))[-1],"p",cat)
    assert not at_most_one(list(traverse_scope(qualified_tree(bad,cat)))[-1],"p",cat)


def test_grouped_derived_dimension_traces_physical_column():
    cat = fixture()
    r = Requirements(outputs=None,simple_metric=None,percentage_outputs=[],instructions=[],
        physical_grouping={"dimensions":[{"table":"parents","column":"id"}]})
    sql = "WITH x AS (SELECT id AS ident FROM parents) SELECT ident,COUNT(*) FROM x GROUP BY ident"
    assert not semantic_requirement_errors(r,sql,cat,entity_rules={})


def test_independent_nonempty_fixture_exposes_sibling_fanout():
    import sqlite3
    from app.execution.service import ExecutionResult
    from app.text_to_sql.grain import result_grain_errors
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
          CREATE TABLE parents(id INTEGER PRIMARY KEY);
          CREATE TABLE left_items(id INTEGER PRIMARY KEY,parent_id INTEGER,amount INTEGER);
          CREATE TABLE right_items(id INTEGER PRIMARY KEY,parent_id INTEGER,amount INTEGER);
          INSERT INTO parents VALUES(1),(2);
          INSERT INTO left_items VALUES(1,1,5),(2,1,7);
          INSERT INTO right_items VALUES(1,1,9),(2,1,10),(3,1,11);
        """)
        bad = "SELECT p.id,SUM(l.amount),COUNT(r.id) FROM parents p LEFT JOIN left_items l ON l.parent_id=p.id LEFT JOIN right_items r ON r.parent_id=p.id GROUP BY p.id"
        good = ("WITH l AS (SELECT parent_id,SUM(amount) n FROM left_items GROUP BY parent_id), "
                "r AS (SELECT parent_id,COUNT(*) n FROM right_items GROUP BY parent_id) "
                "SELECT p.id,l.n,COALESCE(r.n,0) FROM parents p LEFT JOIN l ON l.parent_id=p.id LEFT JOIN r ON r.parent_id=p.id ORDER BY p.id")
        assert db.execute(bad).fetchall() == [(1,36,6),(2,None,0)]
        assert db.execute(good).fetchall() == [(1,12,3),(2,None,0)]
    result = ExecutionResult(columns=["id","n"],rows=[{"id":1,"n":5},{"id":1,"n":7}])
    assert result_grain_errors(result,[0])
    assert not result_grain_errors(result,[0,1])
    assert not result_grain_errors(result,[])


def test_complete_unique_constraint_not_single_column_hint():
    from app.text_to_sql.grain import at_most_one
    from app.text_to_sql.requirements import qualified_tree
    from sqlglot.optimizer.scope import traverse_scope
    cat=catalog_from_data({"tables":[
        {"name":"parents","primary_key":["id"],"columns":[{"name":"id"},{"name":"year"}]},
        {"name":"details","columns":[{"name":"parent_id","key":"UNI"},{"name":"year"},{"name":"amount"}],
         "unique_constraints":[["parent_id","year"]]}]})
    sql="SELECT p.id,d.amount FROM parents p LEFT JOIN details d ON d.parent_id=p.id"
    def proof(s):
        return at_most_one(list(traverse_scope(qualified_tree(s,cat)))[-1],"p",cat)
    assert not proof(sql)
    assert proof(sql+" AND d.year=p.year")


def test_derived_join_checks_complete_traceable_physical_relationship():
    from app.text_to_sql.correctness import join_errors
    cat=fixture()
    good=("WITH totals AS (SELECT parent_id,SUM(amount) n FROM left_items GROUP BY parent_id) "
          "SELECT p.id,t.n FROM parents p LEFT JOIN totals t ON p.id=t.parent_id")
    assert not join_errors(qualified_tree(good,cat),cat)
    bad=("WITH totals AS (SELECT id,SUM(amount) n FROM left_items GROUP BY id) "
         "SELECT p.id,t.n FROM parents p LEFT JOIN totals t ON p.id=t.id")
    assert join_errors(qualified_tree(bad,cat),cat)


def test_explicit_complete_population_requires_optional_join_preservation():
    from app.company.entity_rules import EntityRule
    cat = fixture()
    rules = {"parent": EntityRule(description="Parent record", table="parents", key="id")}
    req = Requirements(outputs=None, simple_metric=None, entity_population="parent",
                       preserve_root_rows=True, percentage_outputs=[], instructions=[])
    def check(sql, contract=req):
        return semantic_requirement_errors(contract, sql, cat, entity_rules=rules)
    code = "root_row_preservation_unproved"
    good = ("SELECT p.id,COUNT(l.id) FROM parents p LEFT JOIN left_items l "
            "ON l.parent_id=p.id GROUP BY p.id")
    assert not check(good)
    assert code in check(good.replace("LEFT JOIN", "JOIN"))
    assert code in check(good.replace("GROUP BY", "WHERE l.amount>0 GROUP BY"))
    assert not check(good.replace("GROUP BY", "AND l.amount>0 GROUP BY"))
    assert not check(good.replace("GROUP BY", "WHERE p.id>0 GROUP BY"))
    assert code in check(good + " HAVING COUNT(l.id)>0")
    assert code in check(good + " LIMIT 1")
    assert code not in check(good.replace("LEFT JOIN", "JOIN"),
                             req.model_copy(update={"preserve_root_rows": False}))


def test_root_preservation_through_projection_chain_and_preaggregation():
    from app.company.entity_rules import EntityRule
    cat = fixture()
    rules = {"parent": EntityRule(description="Parent", table="parents", key="id")}
    req = Requirements(outputs=None, simple_metric=None, entity_population="parent",
                       preserve_root_rows=True, percentage_outputs=[], instructions=[])
    good = ("WITH root_rows AS (SELECT id FROM parents), totals AS "
            "(SELECT parent_id,COUNT(*) n FROM left_items GROUP BY parent_id) "
            "SELECT p.id,COALESCE(t.n,0) FROM root_rows p LEFT JOIN totals t ON p.id=t.parent_id")
    # The pre-existing entity population proof does not trace a derived
    # anchor in a multi-source scope; check this obligation independently.
    from app.text_to_sql.population_preservation import preserves_root_on_joins
    def proof(sql):
        scope = list(traverse_scope(qualified_tree(sql,cat)))[-1]
        return preserves_root_on_joins(scope,rules["parent"])
    assert proof(good)
    assert not proof(good.replace("LEFT JOIN", "JOIN"))
    assert not proof(good + " WHERE t.n>0")
    assert proof("SELECT p.id FROM (SELECT id FROM parents) p")


def test_preservation_contract_requires_explicit_entity_population():
    import pytest
    with pytest.raises(ValueError):
        Requirements(outputs=None, simple_metric=None, preserve_root_rows=True,
                     percentage_outputs=[], instructions=[])


def test_zero_match_fixture_demonstrates_join_population_loss():
    import sqlite3
    with sqlite3.connect(":memory:") as db:
        db.executescript("CREATE TABLE parents(id INTEGER PRIMARY KEY);"
                         "CREATE TABLE left_items(id INTEGER PRIMARY KEY,parent_id INTEGER,amount INTEGER);"
                         "INSERT INTO parents VALUES(1),(2); INSERT INTO left_items VALUES(1,1,5);")
        sql = ("SELECT p.id,COUNT(l.id) FROM parents p LEFT JOIN left_items l "
               "ON l.parent_id=p.id GROUP BY p.id ORDER BY p.id")
        assert db.execute(sql).fetchall() == [(1,1),(2,0)]
        assert db.execute(sql.replace("LEFT JOIN","JOIN")).fetchall() == [(1,1)]
        assert db.execute(sql.replace("GROUP BY","WHERE l.amount>0 GROUP BY")).fetchall() == [(1,1)]


def test_reaggregated_measure_detects_two_hop_fanout():
    from app.text_to_sql.grain import derived_measure_fanout_errors
    cat = fixture()
    base = ("WITH totals AS (SELECT parent_id,SUM(amount) n FROM left_items GROUP BY parent_id) "
            "SELECT SUM(t.n) FROM totals t JOIN parents p ON p.id=t.parent_id")
    expanded = base + " JOIN right_items r ON r.parent_id=p.id"
    assert not derived_measure_fanout_errors(qualified_tree(base,cat),cat)
    assert derived_measure_fanout_errors(qualified_tree(expanded,cat),cat)
    assert derived_measure_fanout_errors(qualified_tree(expanded.replace("SUM(t.n)","AVG(t.n)"),cat),cat)
    assert not derived_measure_fanout_errors(qualified_tree(expanded.replace("SUM(t.n)","MAX(t.n)"),cat),cat)
    assert not derived_measure_fanout_errors(qualified_tree(expanded.replace("SUM(t.n)","SUM(DISTINCT t.n)"),cat),cat)
    assert derived_measure_fanout_errors(qualified_tree(expanded + " GROUP BY t.parent_id",cat),cat)


def test_reaggregated_measure_accepts_unique_preaggregated_sibling():
    from app.text_to_sql.grain import derived_measure_fanout_errors
    cat = fixture()
    sql = ("WITH l AS (SELECT parent_id,SUM(amount) n FROM left_items GROUP BY parent_id), "
           "r AS (SELECT parent_id,COUNT(*) n FROM right_items GROUP BY parent_id) "
           "SELECT SUM(l.n) FROM l JOIN parents p ON p.id=l.parent_id "
           "LEFT JOIN r ON r.parent_id=p.id")
    assert not derived_measure_fanout_errors(qualified_tree(sql,cat),cat)


def test_derived_measure_multiplication_with_nonempty_fixture():
    import sqlite3
    with sqlite3.connect(":memory:") as db:
        db.executescript("CREATE TABLE parents(id INTEGER PRIMARY KEY);"
                         "CREATE TABLE left_items(id INTEGER PRIMARY KEY,parent_id INTEGER,amount INTEGER);"
                         "CREATE TABLE right_items(id INTEGER PRIMARY KEY,parent_id INTEGER,amount INTEGER);"
                         "INSERT INTO parents VALUES(1),(2);"
                         "INSERT INTO left_items VALUES(1,1,5),(2,1,7),(3,2,8);"
                         "INSERT INTO right_items VALUES(1,1,1),(2,1,1),(3,2,1);")
        base = ("WITH totals AS (SELECT parent_id,SUM(amount) n FROM left_items GROUP BY parent_id) "
                "SELECT SUM(t.n) FROM totals t JOIN parents p ON p.id=t.parent_id")
        assert db.execute(base).fetchone() == (20,)
        assert db.execute(base + " JOIN right_items r ON r.parent_id=p.id").fetchone() == (32,)
        avg = base.replace("SUM(t.n)","AVG(t.n)")
        assert db.execute(avg).fetchone() == (10.0,)
        assert abs(db.execute(avg + " JOIN right_items r ON r.parent_id=p.id").fetchone()[0] - 32/3) < 1e-9
