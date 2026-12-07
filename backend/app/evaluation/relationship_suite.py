"""Optional catalog-derived FK smoke cases, not reviewed business semantics.

One positive and one negative relationship count per complete authorized FK
group. Deterministic references are evaluation-only. Never expose reference
SQL to generation, infer implicit business eligibility or authorize a key.
"""
from __future__ import annotations
import hashlib
import json
from app.database.models import Role
from app.schema_catalog.relationships import relationship_groups
from app.text_to_sql.validator import validate_sql
from app.evaluation.structural_suite import IDENTIFIER


def relationship_cases(catalog, *, role=Role.admin, validate=None):
    if role!=Role.admin:
        raise ValueError("Relationship suite is administrator-only")
    validate=validate or (lambda sql:validate_sql(sql,role,catalog).ok)
    meta={name:{"columns":[c.name for c in catalog.visible_columns(role,name)]}
          for name in catalog.table_names() if catalog.role_can_access_table(role,name)}
    groups=relationship_groups(catalog,meta)
    cases,excluded=[],[]
    seen=set()
    for child,parent,pairs in groups:
        # Disambiguate repeated and self relationships using their exact
        # ordered column mapping; stable compact IDs fit the manifest schema.
        identity=(child,parent,tuple(pairs))
        if identity in seen:
            continue
        seen.add(identity)
        tag=hashlib.sha256(json.dumps(identity,separators=(",",":")).encode()).hexdigest()[:24]
        if not all(IDENTIFIER.fullmatch(s) for s in [child,parent,*[c for pair in pairs for c in pair]]):
            excluded.append({"relationship_id":tag,"reason":"unsupported_identifier"})
            continue
        mapping=", ".join(f"{child}.{a} = {parent}.{b}" for a,b in pairs)
        conditions=" AND ".join(f"c.`{a}` = p.`{b}`" for a,b in pairs)
        for negated in (False,True):
            kind="missing" if negated else "present"
            question=(f"Count physical records in {child} for which "
                      + ("no" if negated else "at least one")
                      + f" matching record exists in {parent}, using exactly the relationship {mapping}. "
                      "Count each source record once, with no additional filters.")
            sql=(f"SELECT COUNT(*) AS record_count FROM `{child}` c WHERE "
                 + ("NOT " if negated else "")
                 + f"EXISTS (SELECT 1 FROM `{parent}` p WHERE {conditions})")
            if validate(sql):
                cases.append({"id":f"fk_{tag}_{kind}","category":"structural_relationship",
                              "question":question,"reference_sql":sql})
            else:
                excluded.append({"relationship_id":tag,"reason":kind+"_reference_rejected"})
    return cases,excluded


def main():
    from app.schema_catalog.service import load_catalog
    from app.evaluation.coverage import coverage_report
    cat=load_catalog()
    cases,excluded=relationship_cases(cat)
    print(json.dumps({"coverage":coverage_report(cases,cat),"excluded":excluded,
                      "accuracy_assessed":False},indent=2))


if __name__=="__main__":
    main()
