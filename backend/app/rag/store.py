"""Qdrant hybrid store (Phase 4).

One collection (`documents`) with a dense vector and a named sparse vector
(IDF modifier). Permission filtering happens INSIDE the Qdrant query:
a chunk is visible only if payload.owner_id == caller id OR the caller's
role is in payload.allowed_roles. Dense and sparse candidate lists are
fused with Reciprocal Rank Fusion (k=60) implemented here.
"""
from __future__ import annotations

import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    Modifier,
    PointStruct,
    SparseIndexParams,
    SparseVector,
    SparseVectorParams,
    VectorParams,
)

from app.core.config import get_settings
from app.company.storage_scope import deployment_id, vector_scope
from app.rag.embeddings import _sanitize_proxy_env, get_embedder, sparse_encode

RRF_K = 60
NAMESPACE = uuid.UUID("4c1d2e3f-5a6b-4c7d-8e9f-0a1b2c3d4e5f")


def get_client() -> QdrantClient:
    _sanitize_proxy_env()  # httpx inside qdrant-client chokes on [::1] in NO_PROXY
    return QdrantClient(url=get_settings().qdrant_url, timeout=30)


def collection_name() -> str:
    return get_settings().qdrant_documents_collection


def ensure_collection(client: QdrantClient) -> None:
    name = collection_name()
    if client.collection_exists(name):
        return
    dim = get_embedder().dim
    client.create_collection(
        collection_name=name,
        vectors_config={"dense": VectorParams(size=dim, distance=Distance.COSINE)},
        sparse_vectors_config={
            "sparse": SparseVectorParams(index=SparseIndexParams(on_disk=False), modifier=Modifier.IDF)
        },
    )


def _permission_filter(user_id: int, role: str) -> Filter:
    return Filter(
        must=[vector_scope()],
        should=[
            FieldCondition(key="owner_id", match=MatchValue(value=user_id)),
            FieldCondition(key="allowed_roles", match=MatchValue(value=role)),
        ]
    )


def index_chunks(client: QdrantClient, *, document: dict, chunks: list[dict]) -> None:
    ensure_collection(client)
    embedder = get_embedder()
    dense_vectors = embedder.embed([c["text"] for c in chunks])
    points = []
    for chunk, dense in zip(chunks, dense_vectors):
        idx, vals = sparse_encode(chunk["text"])
        point_id = str(uuid.uuid5(NAMESPACE, f"{deployment_id()}:{document['id']}:{chunk['chunk_index']}"))
        chunk["point_id"] = point_id
        points.append(
            PointStruct(
                id=point_id,
                vector={"dense": dense, "sparse": SparseVector(indices=idx, values=vals)},
                payload={
                    "deployment_id": document.get("deployment_id") or deployment_id(),
                    "doc_id": document["id"],
                    "chunk_id": chunk["db_id"],
                    "chunk_index": chunk["chunk_index"],
                    "title": document["title"],
                    "section": chunk.get("section", ""),
                    "page": chunk.get("page"),
                    "owner_id": document["owner_id"],
                    "allowed_roles": document["allowed_roles"],
                    "text": chunk["text"],
                },
            )
        )
    if points:
        client.upsert(collection_name=collection_name(), points=points, wait=True)


def delete_document_points(client: QdrantClient, doc_id: int) -> None:
    from qdrant_client.models import FilterSelector

    if not client.collection_exists(collection_name()):
        return
    client.delete(
        collection_name=collection_name(),
        wait=True,
        points_selector=FilterSelector(
            filter=Filter(must=[vector_scope(), FieldCondition(key="doc_id", match=MatchValue(value=doc_id))])
        ),
    )


def hybrid_search(
    client: QdrantClient, *, query: str, user_id: int, role: str,
    top_k: int | None = None, candidate_k: int | None = None,
) -> list[dict]:
    """Permission-filtered dense+sparse retrieval fused with RRF.

    Each result: payload fields + rrf_score + dense_score (or None).
    """
    settings = get_settings()
    top_k = top_k or settings.rag_top_k
    candidate_k = candidate_k or settings.rag_candidate_k
    if not client.collection_exists(collection_name()):
        return []
    flt = _permission_filter(user_id, role)
    embedder = get_embedder()
    dense_vec = embedder.embed([query])[0]
    idx, vals = sparse_encode(query)

    dense_hits = client.query_points(
        collection_name=collection_name(), query=dense_vec, using="dense",
        query_filter=flt, limit=candidate_k, with_payload=True,
    ).points
    sparse_hits = client.query_points(
        collection_name=collection_name(),
        query=SparseVector(indices=idx, values=vals), using="sparse",
        query_filter=flt, limit=candidate_k, with_payload=True,
    ).points

    fused: dict[str, dict] = {}
    for rank, hit in enumerate(dense_hits):
        entry = fused.setdefault(hit.id, {"payload": hit.payload, "dense_score": hit.score, "rrf": 0.0})
        entry["rrf"] += 1.0 / (RRF_K + rank + 1)
    for rank, hit in enumerate(sparse_hits):
        entry = fused.setdefault(hit.id, {"payload": hit.payload, "dense_score": None, "rrf": 0.0})
        entry["rrf"] += 1.0 / (RRF_K + rank + 1)

    results = []
    for point_id, entry in fused.items():
        payload = entry["payload"] or {}
        results.append({
            "point_id": point_id,
            "deployment_id": payload.get("deployment_id"),
            "doc_id": payload.get("doc_id"),
            "chunk_id": payload.get("chunk_id"),
            "title": payload.get("title"),
            "section": payload.get("section", ""),
            "page": payload.get("page"),
            "text": payload.get("text", ""),
            "rrf_score": round(entry["rrf"], 6),
            "dense_score": entry["dense_score"],
        })
    results.sort(key=lambda r: r["rrf_score"], reverse=True)
    from app.rag.access import authorized_candidates
    return authorized_candidates(results, user_id=user_id, role=role)[:top_k]
