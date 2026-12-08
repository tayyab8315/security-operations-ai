"""Live checks and explicit binding of fresh, dedicated pilot resources.

The bootstrap command is a trusted operator action; normal startup only
checks. No write operation is performed against the business database.
Resource ownership markers detect accidental reuse, not malicious
infrastructure administrators or network misrouting. Dedicated services
and least-privilege credentials remain mandatory.
"""
from __future__ import annotations
import argparse
import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import inspect, text
from app.company.registry import get_company_profile
from app.company.pilot_binding import check_pilot_configuration
from app.company.binding import validate_deployment_binding
from app.core.config import get_settings

APP_TABLES={"users_app","role_permissions_app","audit_log","documents",
            "conversations","chat_messages","document_chunks","semantic_table_revisions",
            "tenant_registrations","tenant_memberships"}
CHECKPOINT_TABLES={"checkpoints","checkpoint_blobs","checkpoint_writes","checkpoint_migrations"}
MARKER="company_deployment_binding"
REDIS_KEY="company:deployment:binding"


def readonly_grants(grants, database):
    """Conservative direct grants only; reject roles, global SELECT, write,
    EXECUTE, FILE, GRANT OPTION and unfamiliar grant forms."""
    saw_select=False
    for line in grants:
        upper=line.upper()
        if "WITH GRANT OPTION" in upper or "WITH ADMIN OPTION" in upper:
            return False
        m=re.match(r"^GRANT (.+?) ON (.+?) TO ",line,re.I)
        if not m:
            return False
        privilege,target=m.group(1).upper(),m.group(2).replace("\x60","")
        if privilege=="USAGE" and target=="*.*":
            continue
        if privilege=="SELECT" and target==database+".*":
            saw_select=True
            continue
        # Table-level SELECT grants on the reviewed schema are also valid.
        if privilege=="SELECT" and target.startswith(database+".") and re.fullmatch(r"[a-z_][a-z0-9_]*",target.split(".",1)[1]):
            saw_select=True
            continue
        return False
    return saw_select


def fingerprint(settings,profile):
    # Store only an opaque HMAC, not secrets or raw connection settings.
    info={"profile":profile.model_dump(mode="json"),
          "business_host":settings.business_db_host,"business_port":settings.business_db_port,
          "app_host":settings.app_db_host,"app_port":settings.app_db_port}
    return hmac.new(settings.jwt_secret.encode(),json.dumps(info,sort_keys=True).encode(),hashlib.sha256).hexdigest()


def check_business(settings):
    from app.database.business import get_business_engine
    from app.schema_catalog.drift import inspect_live
    from app.schema_catalog.service import load_catalog
    with get_business_engine().connect() as conn:
        database,principal=conn.execute(text("SELECT DATABASE(), CURRENT_USER()")).one()
        if database!=settings.business_db_name or str(principal).split("@",1)[0]!=settings.business_db_user:
            raise ValueError("Unexpected business database principal")
        grants=[str(row[0]) for row in conn.execute(text("SHOW GRANTS"))]
        if not readonly_grants(grants,database):
            raise ValueError("Business database account lacks provably SELECT-only direct grants")
        conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
    if inspect_live(load_catalog()):
        raise ValueError("Live business schema differs from reviewed catalog")


def app_state(conn,settings,mark,bootstrap):
    db,user,schemas=conn.execute(text("SELECT current_database(), current_user, current_schemas(false)")).one()
    if list(schemas)!=["public"]:
        raise ValueError("Pilot application schema search path must be public only")
    if db!=settings.app_db_name or user!=settings.app_db_user:
        raise ValueError("Unexpected application database principal")
    names=set(inspect(conn).get_table_names(schema="public"))
    if not APP_TABLES.issubset(names) or names-(APP_TABLES|CHECKPOINT_TABLES|{"alembic_version",MARKER}):
        raise ValueError("Unexpected application schema; migrate dedicated database first")
    if MARKER in names:
        values=conn.execute(text("SELECT fingerprint FROM public.company_deployment_binding")).scalars().all()
        if values!=[mark]:
            raise ValueError("Application database is bound to another deployment")
        return True
    if not bootstrap:
        raise ValueError("Application database not bound")
    for name in sorted(names-{"alembic_version","checkpoint_migrations"}):
        # Names were checked against fixed allowlist above.
        if conn.execute(text("SELECT EXISTS (SELECT 1 FROM public."+name+" LIMIT 1)")).scalar_one():
            raise ValueError("Unbound application database is not empty")
    return False


def check_document_dir(path,mark,bootstrap):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError("Invalid document storage path")
    marker=path/".company-binding"
    if marker.is_symlink():
        raise ValueError("Invalid document binding file")
    if marker.is_file():
        if marker.read_text(encoding="utf-8").strip()!=mark:
            raise ValueError("Document directory belongs to another deployment")
        return True
    if not bootstrap or (path.exists() and any(path.iterdir())):
        raise ValueError("Document directory not freshly bound")
    return False


def verify_pilot_live(*, bootstrap=False):
    settings=get_settings()
    profile=get_company_profile()
    if profile.runtime!="generic_pilot":
        if bootstrap:
            raise ValueError("Refusing to bind legacy deployment")
        return
    binding=check_pilot_configuration(settings,profile)
    validate_deployment_binding(settings,profile)
    # The initial pilot uses separate dedicated services, not shared DB
    # indexes or multiple collections as a substitute for isolation.
    if urlsplit(settings.redis_url).path not in ("","/","/0"):
        raise ValueError("Pilot requires dedicated Redis DB 0")
    mark=fingerprint(settings,profile)
    check_business(settings)
    from app.database.session import get_app_engine
    from app.core.cache import get_redis
    from app.rag.store import get_client
    from qdrant_client.models import VectorParams,Distance
    from app.evaluation.benchmark import cases
    from app.text_to_sql.validator import validate_sql
    from app.database.models import Role
    if any(not validate_sql(c["reference_sql"],Role.admin).ok for c in cases().values()):
        raise ValueError("Reviewed reference SQL failed authorization or validation")
    redis=get_redis()
    qdrant=get_client()
    try:
        keyspace=redis.info("keyspace")
        if set(keyspace)-{"db0"}:
            raise ValueError("Other Redis databases are in use")
        redis_mark=redis.get(REDIS_KEY)
        if redis_mark is not None and redis_mark!=mark.encode():
            raise ValueError("Redis is bound to another deployment")
        if redis_mark is None and (not bootstrap or redis.dbsize()!=0):
            raise ValueError("Redis is not freshly bound")
        # A dedicated zero-point marker collection binds the service, while
        # the actual document collection remains under the reviewed name.
        qmark="binding_"+binding.deployment_id+"_"+mark[:16]
        collections={c.name for c in qdrant.get_collections().collections}
        if collections-{qmark,binding.qdrant_collection}:
            raise ValueError("Unexpected Qdrant collections")
        if qmark not in collections and (not bootstrap or collections):
            raise ValueError("Qdrant is not freshly bound")
        if qmark in collections and qdrant.count(qmark,exact=True).count!=0:
            raise ValueError("Unexpected binding collection contents")
        path=settings.document_storage_root
        doc_bound=check_document_dir(path,mark,bootstrap)
        with get_app_engine().begin() as conn:
            # Lock only the dedicated app database during binding.
            if bootstrap:
                conn.execute(text("SELECT pg_advisory_xact_lock(78051024)"))
            app_bound=app_state(conn,settings,mark,bootstrap)
            # Validate all resources before writing any markers. Interrupted
            # bootstrap can be retried only with the same binding. Do not
            # delete or clear a conflicting resource.
            if bootstrap:
                if not app_bound:
                    conn.execute(text("CREATE TABLE public.company_deployment_binding "
                                      "(fingerprint VARCHAR(64) PRIMARY KEY)"))
                    conn.execute(text("INSERT INTO public.company_deployment_binding VALUES (:mark)"),{"mark":mark})
                if redis_mark is None and not redis.set(REDIS_KEY,mark,nx=True):
                    raise ValueError("Concurrent Redis binding")
                if qmark not in collections:
                    qdrant.create_collection(collection_name=qmark,vectors_config=VectorParams(size=1,distance=Distance.COSINE))
                if not doc_bound:
                    path.mkdir(mode=0o700,parents=True,exist_ok=True)
                    fd=os.open(path/".company-binding",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                    with os.fdopen(fd,"w",encoding="utf-8") as handle:
                        handle.write(mark+"\n")
    finally:
        qdrant.close()


def main():
    parser=argparse.ArgumentParser(description="Bind fresh dedicated pilot stores after migrations, before seeding users.")
    parser.add_argument("--bind-fresh-resources",action="store_true")
    args=parser.parse_args()
    if not args.bind_fresh_resources:
        parser.error("Explicit fresh-resource binding approval required")
    try:
        verify_pilot_live(bootstrap=True)
        verify_pilot_live()
        print("Pilot binding checks passed. Start the separate admin-only pilot and run reviewed benchmarks.")
    except Exception as exc:
        print("Pilot binding failed:",type(exc).__name__)
        raise SystemExit(1) from None


if __name__=="__main__":
    main()
