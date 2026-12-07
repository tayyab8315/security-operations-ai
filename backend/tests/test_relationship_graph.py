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
