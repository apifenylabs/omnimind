"""OmniMind — Qdrant client wrapper.

Supports two modes:
  - DEV: QdrantLocal (in-memory, no Docker needed)
  - PROD: Qdrant server over gRPC/REST (Docker required)
"""

import logging
from typing import Optional

from qdrant_client import QdrantClient
from qdrant_client.http.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
    ScoredPoint,
)
from qdrant_client.local.qdrant_local import QdrantLocal

from .config import DEPLOY_MODE, QDRANT_HOST, QDRANT_PORT, QDRANT_COLLECTION, EMBEDDING_DIM

logger = logging.getLogger("omnimind.qdrant")


def create_qdrant_client() -> QdrantClient:
    """Create and return a configured QdrantClient.

    In dev mode, uses an in-memory local instance.
    In prod mode, connects to a running Qdrant server.
    """
    if DEPLOY_MODE == "dev":
        client = QdrantClient(location=":memory:")
        logger.info("Qdrant: using in-memory local mode")
    else:
        client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
        logger.info("Qdrant: connecting to %s:%s", QDRANT_HOST, QDRANT_PORT)
    return client


def ensure_collection(client: QdrantClient) -> bool:
    """Ensure the memories collection exists with correct vector config."""
    try:
        collections = client.get_collections().collections
        names = [c.name for c in collections]
        if QDRANT_COLLECTION not in names:
            client.create_collection(
                collection_name=QDRANT_COLLECTION,
                vectors_config=VectorParams(size=EMBEDDING_DIM, distance=Distance.COSINE),
            )
            logger.info("Created Qdrant collection '%s'", QDRANT_COLLECTION)
        return True
    except Exception as e:
        logger.error("Qdrant setup failed: %s", e)
        return False


def upsert_vector(client: QdrantClient, record_id: str, vector: list[float], user_id: str) -> bool:
    """Store a vector point in Qdrant."""
    try:
        client.upsert(
            collection_name=QDRANT_COLLECTION,
            points=[
                PointStruct(
                    id=record_id,
                    vector=vector,
                    payload={"record_id": record_id, "user_id": user_id},
                )
            ],
        )
        return True
    except Exception as e:
        logger.error("Qdrant upsert failed: %s", e)
        return False


def search_vectors(
    client: QdrantClient, query_vector: list[float], user_id: str, top_k: int = 10
) -> list[ScoredPoint]:
    """Search Qdrant for similar vectors, filtered by user_id."""
    try:
        return client.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=query_vector,
            limit=top_k,
            query_filter=Filter(
                must=[FieldCondition(key="user_id", match=MatchValue(value=user_id))]
            ),
        )
    except Exception as e:
        logger.error("Qdrant search failed: %s", e)
        return []


def delete_vector(client: QdrantClient, record_id: str) -> bool:
    """Delete a vector point from Qdrant."""
    try:
        client.delete(
            collection_name=QDRANT_COLLECTION,
            points_selector=[record_id],
        )
        return True
    except Exception as e:
        logger.error("Qdrant delete failed: %s", e)
        return False
