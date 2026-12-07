"""Compare first-attempt benchmark evidence on identical question/reference manifests.

No provider calls, SQL execution, or semantic approval. Legacy reports without
references for failed cases cannot prove manifest equivalence.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean, median
from math import ceil


def reference_hash(sql):
    return hashlib.sha256(sql.encode("utf-8")).hexdigest()


def index(report):
    rows=report["cases"]
    result={c["id"]:c for c in rows}
    if not rows or len(result)!=len(rows):
        raise ValueError("Empty report or duplicate cases")
    return result


def first(case):
    attempts=case.get("attempts") or []
    if not attempts:
        return None
    value=attempts[0]
    if value.get("id")!=case["id"]:
        raise ValueError("Attempt ID mismatch")
    return value


def reference_digest(case):
    result=first(case) or {}
    digest=case.get("reference_sha256")
    sql=result.get("reference_sql")
    if isinstance(sql,str) and sql:
        actual=reference_hash(sql)
        if digest is not None and digest!=actual:
            raise ValueError("Reference hash mismatch")
        return actual
    return digest


def reported_calls(attempt):
    usage=attempt.get("usage")
    if not isinstance(usage,dict):
        return None
    def valid(value):
        return type(value) is int and value>=0
    # The actual chat/benchmark API reports the workflow and SQL engine
    # separately. Do not treat one missing component as zero, or add an
    # aggregate field on top of its components.
    workflow,engine=usage.get("workflow_llm_calls"),usage.get("engine_llm_calls")
    if valid(workflow) and valid(engine):
        return workflow+engine
    total=usage.get("llm_calls")
    return total if valid(total) else None


def stats(cases):
    attempts=[a for c in cases if (a:=first(c)) is not None]
    passed=sum(a.get("status")=="passed" and a.get("route")=="database"
        and (a.get("verification") or {}).get("db_status")=="ok"
        and (a.get("query_details") or {}).get("verified") is True
        and isinstance(a.get("generated_sql"),str) and bool(a["generated_sql"])
        for a in attempts)
    durations=sorted(a["elapsed_ms"] for a in attempts if isinstance(a.get("elapsed_ms"),(int,float)) and a["elapsed_ms"]>=0)
    calls=[n for a in attempts if (n:=reported_calls(a)) is not None]
    return {"total":len(cases),"attempted":len(attempts),"passed":passed,
            "full_suite_accuracy":round(100*passed/len(cases),4),
            "latency_samples":len(durations),"median_ms":median(durations) if durations else None,
            "p95_ms":durations[ceil(.95*len(durations))-1] if durations else None,
            "llm_call_samples":len(calls),"total_reported_llm_calls":sum(calls) if calls else None,
            "mean_reported_llm_calls":round(mean(calls),3) if calls else None}


def compare(before,after):
    left,right=index(before),index(after)
    if set(left)!=set(right):
        raise ValueError("Different case IDs; compare the same suite")
    missing=[]
    for cid,a in left.items():
        b=right[cid]
        if a["question"]!=b["question"] or a.get("category")!=b.get("category"):
            raise ValueError("Question or category changed")
        x,y=reference_digest(a),reference_digest(b)
        if not x or not y:
            missing.append(cid)
        elif x!=y:
            raise ValueError("Reference SQL changed")
    one,two=stats(list(left.values())),stats(list(right.values()))
    return {"before":one,"after":two,"accuracy_change_percentage_points":round(two["full_suite_accuracy"]-one["full_suite_accuracy"],4),
            "reference_manifest_verified":not missing,"unverified_reference_count":len(missing),
            "same_dataset_and_model_verified":False,"semantic_accuracy_assessed":False,
            "production_approved":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--before",type=Path,required=True)
    p.add_argument("--after",type=Path,required=True)
    a=p.parse_args()
    try:
        result=compare(json.loads(a.before.read_text(encoding="utf-8")),json.loads(a.after.read_text(encoding="utf-8")))
        print(json.dumps(result,indent=2))
        raise SystemExit(0 if result["reference_manifest_verified"] else 1)
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print("Comparison rejected:",type(exc).__name__)
        raise SystemExit(2) from None


if __name__=="__main__":
    main()
