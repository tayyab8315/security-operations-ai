"""Synthetic factory dataset and pilot profile for disposable acceptance services.

Never use on a production or security deployment. Fixed fixture database and
table names, explicit opt-in, loopback hosts, empty schema check. All inserted
rows are fictional. No LLM credentials are required.
"""
import json
import os
from pathlib import Path
import hashlib
import uuid

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL

ROOT=Path(__file__).resolve().parents[2]
FOLDER=ROOT/"storage/private/acceptance"
DDL=[
    "CREATE TABLE production_lines (line_id INT PRIMARY KEY, name VARCHAR(80) NOT NULL)",
    "CREATE TABLE machines (machine_id INT PRIMARY KEY, line_id INT NOT NULL, state VARCHAR(20) NOT NULL, name VARCHAR(80), api_key VARCHAR(80), FOREIGN KEY(line_id) REFERENCES production_lines(line_id))",
    "CREATE TABLE machine_events (event_id INT PRIMARY KEY, machine_ref INT NOT NULL, minutes INT NOT NULL, FOREIGN KEY(machine_ref) REFERENCES machines(machine_id))",
]
ROWS=[
    "INSERT INTO production_lines VALUES (1,'Weaving'),(2,'Dyeing'),(3,'Finishing')",
    "INSERT INTO machines VALUES (1,1,'RUNNING','Loom A','fixture-secret'),(2,1,'STOPPED','Loom B','fixture-secret'),(3,2,'RUNNING','Dye A','fixture-secret')",
    "INSERT INTO machine_events VALUES (1,1,30),(2,1,15),(3,2,20)",
]
CASES=[
    ("q001","How many running machines are there?","SELECT COUNT(*) AS n FROM machines WHERE state='RUNNING'",[[2]]),
    ("q002","How many machines are there in total?","SELECT COUNT(*) AS n FROM machines",[[3]]),
    ("q003","Return each line ID and total machine count, including lines with no machines.","SELECT l.line_id,COUNT(m.machine_id) AS n FROM production_lines l LEFT JOIN machines m ON m.line_id=l.line_id GROUP BY l.line_id",[[1,2],[2,1],[3,0]]),
    ("q004","Return each line ID and running machine count, including lines with none.","SELECT l.line_id,(SELECT COUNT(*) FROM machines m WHERE m.line_id=l.line_id AND m.state='RUNNING') AS n FROM production_lines l",[[1,1],[2,1],[3,0]]),
    ("q005","Return machine ID and total event minutes, with zero for machines without events.","SELECT m.machine_id,COALESCE((SELECT SUM(e.minutes) FROM machine_events e WHERE e.machine_ref=m.machine_id),0) AS n FROM machines m",[[1,45],[2,20],[3,0]]),
    ("q006","Return the IDs of machines without any events.","SELECT m.machine_id FROM machines m WHERE NOT EXISTS (SELECT 1 FROM machine_events e WHERE e.machine_ref=m.machine_id)",[[3]]),
    ("q007","How many distinct machines have event records?","SELECT COUNT(DISTINCT machine_ref) AS n FROM machine_events",[[2]]),
    ("q008","How many minutes were recorded across all events?","SELECT SUM(minutes) AS n FROM machine_events",[[65]]),
    ("q009","Kitni machines STOPPED state mein hain?","SELECT COUNT(*) AS n FROM machines WHERE state='STOPPED'",[[1]]),
    ("q010","ہر پروڈکشن لائن کی آئی ڈی اور نام بتائیں۔","SELECT line_id,name FROM production_lines",[[1,"Weaving"],[2,"Dyeing"],[3,"Finishing"]]),
]


def main():
    if os.environ.get("ACCEPTANCE_FIXTURE")!="disposable" or os.environ.get("BUSINESS_DB_NAME")!="acceptance_factory_business":
        raise SystemExit("Explicit disposable fixture settings required")
    if os.environ.get("BUSINESS_DB_HOST") not in ("127.0.0.1","localhost"):
        raise SystemExit("Only local disposable fixture services supported")
    if FOLDER.exists():
        raise SystemExit("Fixture folder exists; use a fresh checkout or disposable directory")
    FOLDER.mkdir(parents=True,mode=0o700)
    engine=create_engine(URL.create("mariadb+pymysql",username="root",
        password=os.environ["ACCEPTANCE_ROOT_PASSWORD"],host=os.environ["BUSINESS_DB_HOST"],
        port=int(os.environ["BUSINESS_DB_PORT"]),database=os.environ["BUSINESS_DB_NAME"]))
    try:
        with engine.begin() as conn:
            if inspect(conn).get_table_names() or inspect(conn).get_view_names():
                raise ValueError("Fixture business schema must be empty")
            for sql in DDL+ROWS:
                conn.execute(text(sql))
            # This account is created only inside the disposable test DB.
            user=os.environ["BUSINESS_DB_USER"]
            password=os.environ["BUSINESS_DB_PASSWORD"]
            if user!="acceptance_factory_ro" or not password.isalnum():
                raise ValueError("Invalid disposable fixture account")
            conn.execute(text("CREATE USER 'acceptance_factory_ro'@'%' IDENTIFIED BY :password"),{"password":password})
            conn.execute(text("GRANT SELECT ON acceptance_factory_business.* TO 'acceptance_factory_ro'@'%'"))
    finally:
        engine.dispose()
    # Use production discovery and review functions; no guessed business values.
    from app.onboarding.discovery import discover_catalog,draft_profile
    from app.onboarding.review import Review,build_reviewed_candidate
    from app.company.registry import CompanyProfile
    from app.core.config import get_settings
    s=get_settings()
    ro=create_engine(s.business_db_url)
    try:
        with ro.connect() as conn:
            catalog=discover_catalog(inspect(conn),s.business_db_name)
    finally:
        ro.dispose()
    def save(name,value):
        path=FOLDER/name
        path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")
        path.chmod(0o600)
        return path
    cat=save("catalog.json",catalog)
    raw=cat.read_bytes()
    sha=lambda b:hashlib.sha256(b).hexdigest()
    p=draft_profile("acceptance_factory","Fixture Manufacturing","manufacturing",cat)
    review=Review(catalog_sha256=sha(raw),reviewer="synthetic-fixture",
        business_meanings_confirmed=True,permissions_confirmed=True,identity_mapping_confirmed=True,
        business_domains=["manufacturing"],entity_rules={
            "running_machine":{"description":"Machine whose state is RUNNING","table":"machines","key":"machine_id","filters":{"state":"RUNNING"}},
            "machine":{"description":"Any machine","table":"machines","key":"machine_id"}},
        metric_entities={"running_machine_count":"running_machine","machine_count":"machine"},
        column_grants={"admin":{"production_lines":["line_id","name"],"machines":["machine_id","line_id","state","name"],"machine_events":["event_id","machine_ref","minutes"]},
                       "client":{"machines":["machine_id","name"]}})
    value=build_reviewed_candidate(p,raw,catalog,review)["profile"]
    suite=save("benchmark.json",[{"id":i,"category":"manufacturing","question":q,"reference_sql":sql} for i,q,sql,_ in CASES])
    save("expected.json",{i:rows for i,_,_,rows in CASES})
    value.update(state="approved",runtime="generic_pilot",benchmark_path=str(suite),identity="Fixture Manufacturing AI assistant.",
        capabilities={"english":"Authorized manufacturing records and documents."},
        pilot_binding=dict(deployment_id=uuid.uuid4().hex,catalog_sha256=sha(raw),benchmark_sha256=sha(suite.read_bytes()),
        business_db_name=s.business_db_name,business_db_user=s.business_db_user,app_db_name=s.app_db_name,app_db_user=s.app_db_user,
        redis_url=s.redis_url,qdrant_url=s.qdrant_url,qdrant_collection=s.qdrant_documents_collection,
        document_storage_dir=str(s.document_storage_root.resolve())))
    save("profile.json",CompanyProfile.model_validate(value).model_dump())
    print("Synthetic fixture prepared; no real company database used.")


if __name__=="__main__":
    main()
