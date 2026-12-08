from app.schema_catalog.service import catalog_from_data
from app.schema_catalog.relationships import relationship_groups, expand_paths
from app.schema_catalog.retrieval import rank_metadata


def test_composite_relationship_requires_every_visible_column():
    cat = catalog_from_data({"tables": [
        {"name":"parent","columns":[{"name":"a"},{"name":"b"}],"primary_key":["a","b"]},
        {"name":"child","columns":[{"name":"x"},{"name":"y"}],"foreign_keys":[{"columns":[
            {"column":"x","referenced_table":"parent","referenced_column":"a"},
            {"column":"y","referenced_table":"parent","referenced_column":"b"}]}]}]})
    meta = {"parent":{"columns":["a"]},"child":{"columns":["x","y"]}}
    assert relationship_groups(cat,meta) == []
    meta["parent"]["columns"].append("b")
    assert relationship_groups(cat,meta) == [("child","parent",(("x","a"),("y","b")))]


def test_paths_do_not_guess_between_equal_length_alternatives():
    groups = [("a","b",()),("b","d",()),("a","c",()),("c","d",())]
    assert expand_paths(["a","d"],groups) == ["a","d"]
    assert expand_paths(["a","d"],groups[:2]) == ["a","d","b"]
    assert expand_paths(["a","z"],groups) == ["a","z"]


def test_embedding_hints_rank_all_visible_tables_without_hiding_any():
    meta = {"widgets":{"columns":["id"]},"orders":{"columns":["id"]}}
    def embed(values):
        return [[1,0] if "widgets" in v else [0,1] for v in values]
    assert rank_metadata("widgets",meta,embed=embed) == ["widgets","orders"]


def test_progressive_scope_preserves_typed_tables_and_complete_bridge():
    from app.schema_catalog.progressive import selection_scope
    from app.text_to_sql.requirements import Requirements
    cat = catalog_from_data({"tables": [
        {"name": "a", "columns": [{"name": "id"}], "primary_key": ["id"]},
        {"name": "b", "columns": [{"name": "id"}, {"name": "a_id"}], "primary_key": ["id"],
         "foreign_keys": [{"columns": [{"column": "a_id", "referenced_table": "a", "referenced_column": "id"}]}]},
        {"name": "c", "columns": [{"name": "b_id"}],
         "foreign_keys": [{"columns": [{"column": "b_id", "referenced_table": "b", "referenced_column": "id"}]}]},
        {"name": "d", "columns": [{"name": "id"}]},
    ]})
    metadata = {name: {"columns": cat.table(name).column_names(), "relationships": []}
                for name in ("a", "b", "c", "d")}
    req = Requirements(outputs=None, simple_metric=None, percentage_outputs=[], instructions=[],
                       physical_aggregates=[{"table": "c", "operation": "count", "output_index": 0}])
    scope = selection_scope("question", metadata, cat, req, top_k=1,
                            rank=lambda *_: ["a", "d", "b", "c"])
    assert set(scope.metadata) == {"a", "b", "c"}
    assert scope.full_names == ("a", "b", "c", "d")
    assert scope.metadata["b"]["foreign_key_groups"][0]["target"] == "a"
    assert metadata["b"]["relationships"] == []
    assert selection_scope("question", metadata, cat, req, top_k=1,
                           rank=lambda *_: ["a", "b", "c", "unauthorized"]) is None


def test_progressive_scope_falls_back_on_ranking_error():
    from app.schema_catalog.progressive import selection_scope
    from app.text_to_sql.requirements import Requirements
    req = Requirements(outputs=None, simple_metric=None, percentage_outputs=[], instructions=[])
    metadata = {"a": {"columns": ["id"]}, "b": {"columns": ["id"]}}
    def broken(*args):
        raise RuntimeError("embedding unavailable")
    assert selection_scope("question", metadata, None, req, top_k=1, rank=broken) is None
