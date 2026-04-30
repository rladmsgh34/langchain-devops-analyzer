"""ChromaDB 기반 패턴 의미 검색.

정확 매칭(`match_pattern`)이 실패했을 때 대체 경로로 사용된다.
ChromaDB를 사용 불가하면 자동으로 비활성화되며, 정확 매칭은 정상 동작한다.
"""

from typing import List, Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)

# 모듈 단위 상태 — 초기화 실패 시 None 유지
_collection = None


def init_index(patterns: List[Dict[str, Any]]) -> bool:
    """인메모리 ChromaDB 컬렉션을 생성하고 패턴들을 임베딩한다.

    각 패턴의 `description` (없으면 `match.all_of` 토큰)을 문서로 사용한다.
    임베딩 모델은 ChromaDB 기본값(all-MiniLM-L6-v2)을 사용하므로 외부 API 키가 필요 없다.

    Returns:
        True: 초기화 성공
        False: ChromaDB 사용 불가 (그래도 정확 매칭은 동작)
    """
    global _collection
    try:
        import chromadb
    except ImportError as e:
        logger.warning(f"ChromaDB import 실패, 의미 검색 비활성화: {e}")
        return False

    try:
        client = chromadb.Client()
        # 기본 L2 대신 코사인 거리 사용 — 텍스트 유사도에 더 적합
        _collection = client.create_collection(
            name="error_patterns",
            metadata={"hnsw:space": "cosine"},
        )
        if not patterns:
            logger.info("ChromaDB 초기화 완료 (인덱스할 패턴 없음)")
            return True

        documents = []
        ids = []
        for p in patterns:
            pid = p.get("id")
            if not pid:
                continue
            # description + match 토큰을 모두 포함시켜 한/영 혼합 쿼리 매칭률을 높인다
            parts = []
            if desc := p.get("description"):
                parts.append(desc)
            parts.extend(p.get("match", {}).get("all_of", []))
            doc = " ".join(parts) if parts else pid
            documents.append(doc)
            ids.append(pid)

        if documents:
            _collection.add(documents=documents, ids=ids)
        logger.info(f"ChromaDB에 {len(documents)}개 패턴 인덱싱 완료")
        return True
    except Exception as e:
        logger.error(f"ChromaDB 초기화 실패: {e}")
        _collection = None
        return False


def is_ready() -> bool:
    """ChromaDB 의미 검색이 준비됐는지 반환."""
    return _collection is not None


def search(query: str, max_distance: float = 0.7) -> Optional[Dict[str, Any]]:
    """쿼리와 가장 가까운 패턴 ID를 반환.

    Args:
        query: 검색할 에러 로그 등 텍스트
        max_distance: 코사인 거리 상한 (0=동일, 1=완전 직교). 기본 0.7은 약한 유사도까지 허용.

    Returns:
        매칭된 경우 `{"id": ..., "distance": ..., "similarity": 1-distance}`
        매칭 없거나 임계값 초과 시 None
    """
    if _collection is None:
        return None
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
    if distance > max_distance:
        return None
    return {
        "id": ids[0][0],
        "distance": float(distance),
        "similarity": float(1.0 - distance),
    }
