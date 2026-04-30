"""ChromaDB 기반 패턴 의미 검색.

정확 매칭(`match_pattern`)이 실패했을 때 대체 경로로 사용된다.
ChromaDB를 사용 불가하면 자동으로 비활성화되며, 정확 매칭은 정상 동작한다.

설정 (환경변수):
    PATTERN_INDEX_DB_PATH       ChromaDB 영속 디렉토리. 비어있으면 인메모리.
    PATTERN_INDEX_EMBED_MODEL   sentence-transformers 모델명.
                                기본: paraphrase-multilingual-MiniLM-L12-v2 (한/영 모두 지원)
    PATTERN_INDEX_MAX_DISTANCE  검색 시 기본 거리 상한 (기본 0.7)
"""

from typing import List, Dict, Any, Optional
import logging
import os

logger = logging.getLogger(__name__)

# 환경변수
DEFAULT_EMBED_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"
EMBED_MODEL = os.getenv("PATTERN_INDEX_EMBED_MODEL", DEFAULT_EMBED_MODEL)
DB_PATH = os.getenv("PATTERN_INDEX_DB_PATH", "").strip()
DEFAULT_MAX_DISTANCE = float(os.getenv("PATTERN_INDEX_MAX_DISTANCE", "0.7"))

# 모듈 단위 상태 — 초기화 실패 시 None 유지
_collection = None


def _build_document(pattern: Dict[str, Any]) -> str:
    """패턴에서 임베딩에 사용할 문서를 만든다.

    description + match 토큰을 결합해 한/영 혼합 쿼리에서도 매칭되도록 한다.
    """
    parts: List[str] = []
    if desc := pattern.get("description"):
        parts.append(desc)
    parts.extend(pattern.get("match", {}).get("all_of", []))
    return " ".join(parts) if parts else pattern.get("id", "")


def init_index(patterns: List[Dict[str, Any]]) -> bool:
    """ChromaDB 컬렉션을 초기화하고 패턴들을 임베딩한다.

    DB_PATH가 설정돼 있으면 PersistentClient 사용 — 컬렉션이 이미 채워져 있으면
    재인덱싱을 건너뛴다. 그렇지 않으면 인메모리 클라이언트.

    Returns:
        True: 초기화 성공
        False: 사용 불가 (정확 매칭은 정상 동작)
    """
    global _collection
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except ImportError as e:
        logger.warning(f"ChromaDB import 실패, 의미 검색 비활성화: {e}")
        return False

    try:
        client = (
            chromadb.PersistentClient(path=DB_PATH) if DB_PATH else chromadb.Client()
        )

        # 다국어 sentence-transformer 임베딩 — 한/영 동시 지원
        embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=EMBED_MODEL
        )

        _collection = client.get_or_create_collection(
            name="error_patterns",
            embedding_function=embed_fn,
            metadata={"hnsw:space": "cosine"},
        )

        if not patterns:
            logger.info("ChromaDB 초기화 완료 (인덱스할 패턴 없음)")
            return True

        # 영속 컬렉션이 이미 채워져 있고 ID 집합이 동일하면 재인덱싱 생략
        existing_ids = set(_collection.get(include=[]).get("ids", []))
        target_ids = {p["id"] for p in patterns if p.get("id")}
        if DB_PATH and existing_ids == target_ids and existing_ids:
            logger.info(
                f"기존 영속 인덱스 재사용 ({len(existing_ids)}개 패턴, 재인덱싱 생략)"
            )
            return True

        # 다른 ID가 있다면 일단 비우고 다시 채운다 (단순한 sync 전략)
        if existing_ids:
            _collection.delete(ids=list(existing_ids))

        documents: List[str] = []
        ids: List[str] = []
        for p in patterns:
            pid = p.get("id")
            if not pid:
                continue
            documents.append(_build_document(p))
            ids.append(pid)

        if documents:
            _collection.add(documents=documents, ids=ids)
        logger.info(
            f"ChromaDB에 {len(documents)}개 패턴 인덱싱 완료 (model={EMBED_MODEL})"
        )
        return True
    except Exception as e:
        logger.error(f"ChromaDB 초기화 실패: {e}")
        _collection = None
        return False


def is_ready() -> bool:
    """ChromaDB 의미 검색이 준비됐는지 반환."""
    return _collection is not None


def add_document(doc_id: str, document: str) -> bool:
    """런타임에 새 문서를 인덱스에 추가한다 (학습 케이스용).

    이미 같은 ID가 있으면 덮어쓴다(upsert).
    """
    if _collection is None:
        return False
    try:
        _collection.upsert(documents=[document], ids=[doc_id])
        return True
    except Exception as e:
        logger.error(f"ChromaDB add_document 실패 ({doc_id}): {e}")
        return False


def search(
    query: str, max_distance: Optional[float] = None
) -> Optional[Dict[str, Any]]:
    """쿼리와 가장 가까운 패턴 ID를 반환.

    Args:
        query: 검색할 에러 로그 등 텍스트
        max_distance: 코사인 거리 상한. None이면 환경변수 기본값 사용.

    Returns:
        매칭된 경우 `{"id": ..., "distance": ..., "similarity": 1-distance}`
        매칭 없거나 임계값 초과 시 None
    """
    if _collection is None:
        return None
    threshold = DEFAULT_MAX_DISTANCE if max_distance is None else max_distance
    try:
        results = _collection.query(query_texts=[query], n_results=1)
    except Exception as e:
        logger.error(f"ChromaDB 검색 실패: {e}")
        return None

    ids = results.get("ids") or []
    distances = results.get("distances") or []
    if not ids or not ids[0] or not distances or not distances[0]:
        return None

    distance = distances[0][0]
    if distance > threshold:
        return None
    return {
        "id": ids[0][0],
        "distance": float(distance),
        "similarity": float(1.0 - distance),
    }
