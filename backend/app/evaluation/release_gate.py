"""Offline acceptance report for a reviewed benchmark and independent review.

A report is NOT a signed deployment approval. No activation or configuration
change occurs. First attempts are used; untested, failures, empty matches and
changed references all count against full-suite accuracy. Manual SQL semantic
review must bind to the actual SQL hash from the first attempt.
"""
import argparse
import hashlib
import json
from pathlib import Path
from app.evaluation.manifest import read_manifest


def sql_hash(sql):
    return hashlib.sha256(sql.encode()).hexdigest()


def assess(manifest,report,reviews,*,target=99.0,min_cases=100):
    if not 0<target<=100 or min_cases<1:
        raise ValueError("Invalid acceptance threshold")
    expected={c["id"]:c for c in manifest}
    actual={c["id"]:c for c in report["cases"]}
    if len(actual)!=len(report["cases"]) or set(expected)!=set(actual):
        raise ValueError("Report does not match manifest IDs")
    if any(actual[i].get("question")!=c["question"] for i,c in expected.items()):
        raise ValueError("Report questions differ from reviewed manifest")
    count=0;semantic=0;passed=0;missing_review=0;unbound_reference=0
    for i,case in actual.items():
        attempts=case.get("attempts") or []
        if not attempts:
            continue
        first=attempts[0]
        reference=expected[i].get("reference_sql")
        if reference is not None:
            expected_digest=sql_hash(reference)
            supplied=case.get("reference_sha256")
            actual_sql=first.get("reference_sql")
            if supplied is not None and supplied!=expected_digest:
                raise ValueError("Manifest reference hash changed")
            if actual_sql is not None and (not isinstance(actual_sql,str) or sql_hash(actual_sql)!=expected_digest):
                raise ValueError("Executed reference SQL changed")
            if supplied is None and actual_sql is None:
                unbound_reference+=1
        if first.get("id")!=i:
            raise ValueError("Attempt ID mismatch")
        count+=1
        sql=first.get("generated_sql")
        verified=(first.get("route")=="database" and (first.get("verification") or {}).get("db_status")=="ok"
                  and (first.get("query_details") or {}).get("verified") is True)
        if first.get("status")=="passed" and verified and isinstance(sql,str) and sql:
            passed+=1
            review=reviews.get(i,{})
            if review.get("sql_sha256")!=sql_hash(sql) or review.get("semantic_correct") is not True or not str(review.get("reviewer","")).strip():
                missing_review+=1
                continue
            semantic+=1
    n=len(expected)
    result_accuracy=100*passed/n
    semantic_accuracy=100*semantic/n
    reasons=[]
    if n<min_cases: reasons.append("insufficient_suite_size")
    if count!=n: reasons.append("incomplete_first_attempts")
    if unbound_reference: reasons.append("unbound_reference_cases")
    if result_accuracy<target: reasons.append("result_accuracy_below_target")
    if semantic_accuracy<target: reasons.append("independently_reviewed_semantic_accuracy_below_target")
    return {"total":n,"first_attempts":count,"result_passed":passed,"semantic_passed":semantic,
            "missing_or_nonpassing_semantic_reviews":missing_review,
            "unbound_reference_cases":unbound_reference,
            "full_suite_first_attempt_result_accuracy":round(result_accuracy,4),
            "full_suite_first_attempt_semantic_accuracy":round(semantic_accuracy,4),
            "target":target,"minimum_cases":min_cases,"benchmark_gate_passed":not reasons,"reasons":reasons,
            "production_approved":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--reviews",type=Path,required=True)
    p.add_argument("--target",type=float,default=99)
    p.add_argument("--minimum-cases",type=int,default=100)
    args=p.parse_args()
    try:
        result=assess(read_manifest(args.manifest),json.loads(args.report.read_text()),
            json.loads(args.reviews.read_text()),target=args.target,min_cases=args.minimum_cases)
        print(json.dumps(result,indent=2))
        raise SystemExit(0 if result["benchmark_gate_passed"] else 1)
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print("Invalid acceptance evidence:",type(exc).__name__)
        raise SystemExit(2) from None


if __name__=="__main__":
    main()
