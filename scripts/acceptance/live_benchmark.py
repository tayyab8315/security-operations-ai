"""Sequential live API benchmark, with durable first attempts.

Run against the private local application, not a remote third-party URL.
This uses the configured real LLM and creates normal chat history. It
does not retry an ambiguous transport failure or mutate business records.
The report contains confidential query results; keep it in private storage.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import tempfile
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def now():
    return datetime.now(timezone.utc).isoformat()


def call(port,path,*,token=None,body=None,timeout=600):
    headers={"Accept":"application/json"}
    if token:
        headers["Authorization"]="Bearer "+token
    data=None
    if body is not None:
        headers["Content-Type"]="application/json"
        data=json.dumps(body).encode()
    req=Request(f"http://127.0.0.1:{port}"+path,data=data,headers=headers)
    with urlopen(req,timeout=timeout) as response:
        return json.load(response)


def save(path,report):
    # Replace using a private file on the same filesystem, never truncate
    # the last completed checkpoint. The output directory is operator-owned.
    fd,name=tempfile.mkstemp(prefix=".benchmark-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as handle:
            json.dump(report,handle,ensure_ascii=False,indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def summarize(report):
    first=[c["attempts"][0] for c in report["cases"] if c["attempts"]]
    passed=sum(r.get("status")=="passed" for r in first)
    failed=sum(r.get("status")=="failed" for r in first)
    categories = {}
    for case in report["cases"]:
        category = case.get("category", "uncategorized")
        bucket = categories.setdefault(category, {"total":0,"completed":0,"passed":0})
        bucket["total"] += 1
        if case["attempts"]:
            bucket["completed"] += 1
            bucket["passed"] += int(case["attempts"][0].get("status")=="passed")
    for bucket in categories.values():
        bucket["full_suite_first_attempt_accuracy"] = round(100*bucket["passed"]/bucket["total"],4)
    report["category_scores"] = categories
    report.update(exported_at=now(),total=len(report["cases"]),completed=len(first),
        passed=passed,failed=failed,excluded=len(first)-passed-failed,
        full_suite_first_attempt_accuracy=round(100*passed/len(report["cases"]),4))


def run(args):
    if not 1<=args.port<=65535:
        raise ValueError("Invalid local port")
    path=args.output.resolve()
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    if path.exists():
        raise ValueError("Report exists; use a fresh output filename")
    token=call(args.port,"/api/auth/login",body={"email":args.email,"password":getpass.getpass("Administrator password: ")})["access_token"]
    context=call(args.port,"/api/company/context",token=token)
    cases=call(args.port,"/api/benchmark/cases",token=token)["cases"]
    if args.suite=="reviewed":
        cases=[c for c in cases if c.get("category") not in ("structural_smoke","structural_relationship")]
    elif args.suite=="structural":
        cases=[c for c in cases if c.get("category")=="structural_smoke"]
    elif args.suite=="relationships":
        cases=[c for c in cases if c.get("category")=="structural_relationship"]
    if not cases or len({c["id"] for c in cases})!=len(cases):
        raise ValueError("Invalid benchmark case list")
    report={"company":context,"suite":args.suite,"started_at":now(),"cases":[{**c,"attempts":[],"result":None} for c in cases]}
    # Exclusive reservation: never overwrite a previous run.
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    os.close(fd)
    summarize(report)
    save(path,report)
    for case in report["cases"]:
        cid=case["id"]
        started=perf_counter()
        # Persist the first-attempt reservation before the POST, so a
        # process crash never masquerades as an unattempted query.
        result={"id":cid,"status":"failed","reason":"Attempt interrupted or response not recorded."}
        case["attempts"]=[result]
        case["result"]=result
        summarize(report)
        save(path,report)
        stop=False
        try:
            result=call(args.port,"/api/benchmark/cases/"+quote(cid,safe="")+"/run",token=token,body={},timeout=args.timeout)
            if not isinstance(result,dict) or result.get("id")!=cid:
                raise ValueError("Invalid case response")
            verification=result.get("verification") or {}
            stop=(verification.get("sql_diagnostics") or {}).get("failure_stage")=="provider_error"
            stop=stop or (verification.get("schema_selection") or {}).get("schema_selection_error")=="provider_error"
            stop=stop or "provider_error" in str((verification.get("routing") or {}).get("status",""))
        except (HTTPError,URLError,TimeoutError,ValueError,OSError):
            result={"id":cid,"status":"failed","reason":"HTTP, transport or invalid response; not retried.",
                    "elapsed_ms":round((perf_counter()-started)*1000)}
            stop=True
        case["attempts"]=[result]
        case["result"]=result
        summarize(report)
        save(path,report)
        print(cid,result.get("status"),f"({report['completed']}/{report['total']})",flush=True)
        if stop:
            print("Stopped on provider or transport failure; report retained.")
            break
    print("Report:",path)
    print("Full-suite first-attempt result accuracy:",report["full_suite_first_attempt_accuracy"])
    return 0 if report["completed"]==report["total"] else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email",required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--timeout",type=int,default=600)
    parser.add_argument("--suite",choices=["reviewed","structural","relationships","all"],default="reviewed")
    parser.add_argument("--confirm-live-model-calls",action="store_true")
    args=parser.parse_args()
    if not args.confirm_live_model_calls or args.timeout<=0:
        parser.error("Explicit live model call consent and positive timeout required")
    try:
        raise SystemExit(run(args))
    except (ValueError,KeyError,TypeError,OSError,HTTPError,URLError) as exc:
        print("Benchmark stopped:",type(exc).__name__)
        raise SystemExit(2) from None


if __name__=="__main__":
    main()
