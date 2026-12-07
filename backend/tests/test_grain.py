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
