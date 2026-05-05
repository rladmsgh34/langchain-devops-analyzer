from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, List, Optional, Any
import json
import logging
import os
from datetime import datetime
from pathlib import Path

import learning_store
import pattern_index

# 로깅 설정
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 패턴 라이브러리 로드
PATTERNS_DIR = Path(__file__).parent / "patterns"


def load_patterns() -> List[Dict[str, Any]]:
    """patterns/*.json 파일을 모두 로드한다. 파일명 알파벳 순으로 평가된다."""
    if not PATTERNS_DIR.exists():
        logger.warning(f"패턴 디렉토리 없음: {PATTERNS_DIR}")
        return []

    patterns = []
    for path in sorted(PATTERNS_DIR.glob("*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                patterns.append(json.load(f))
            logger.info(f"패턴 로드: {path.name}")
        except Exception as e:
            logger.error(f"패턴 로드 실패 {path.name}: {e}")
    return patterns


PATTERNS: List[Dict[str, Any]] = load_patterns()
SEMANTIC_INDEX_READY: bool = pattern_index.init_index(PATTERNS)
learning_store.init_db()


def match_pattern(error_log: str) -> Optional[Dict[str, Any]]:
    """첫 번째로 매칭되는 패턴의 result를 반환. 없으면 None."""
    for pattern in PATTERNS:
        match_rules = pattern.get("match", {})
        all_of = match_rules.get("all_of", [])
        if all_of and all(token in error_log for token in all_of):
            return pattern["result"]
    return None


def _learned_case_to_result(semantic: Dict[str, Any]) -> "AnalysisResult":
    """ChromaDB가 반환한 학습 케이스 ID를 AnalysisResult로 변환한다."""
    chroma_id = semantic["id"]
    case_id = int(chroma_id.removeprefix(learning_store.LEARNED_PREFIX))
    cases = learning_store.list_cases(case_type="success", limit=1000)
    case = next((c for c in cases if c["id"] == case_id), None)
    if case is None:
        # 인덱스에는 있지만 DB에는 없는 비정상 상태 — fallback
        return AnalysisResult(
            pattern_type="learned_case_missing",
            confidence=round(semantic["similarity"], 2),
            suggested_fixes=["학습 케이스 조회 실패 — DB와 인덱스가 동기화되지 않음"],
            similar_cases=[],
            estimated_time_saved="unknown",
            match_method="semantic",
        )
    return AnalysisResult(
        pattern_type="learned_success_case",
        confidence=round(semantic["similarity"], 2),
        suggested_fixes=case.get("fixes_applied") or [],
        similar_cases=[
            {
                "source": "learned_case",
                "case_id": case["id"],
                "framework": case.get("framework"),
                "notes": case.get("notes"),
                "created_at": case.get("created_at"),
            }
        ],
        estimated_time_saved="based_on_prior_success",
        match_method="semantic",
    )


# FastAPI 앱 초기화
app = FastAPI(
    title="DevOps Error Analyzer API",
    description="지휘자 모델의 전문 위성 모듈: 에러 패턴 분석 및 해결책 제안",
    version="1.0.0",
)

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://localhost:5678"
    ).split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 데이터 모델
class AnalysisRequest(BaseModel):
    error_log: str
    project_config: Dict[str, Any]
    framework: str = "unknown"


class AnalysisResult(BaseModel):
    pattern_type: str
    confidence: float
    suggested_fixes: List[str]
    similar_cases: List[Dict[str, Any]]
    estimated_time_saved: str
    match_method: str = "none"  # "exact" | "semantic" | "none"


# 헬스체크 엔드포인트
@app.get("/health")
async def health_check():
    chromadb_status = "ready" if SEMANTIC_INDEX_READY else "unavailable"
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "1.0.0",
        "ai_services": {
            "langchain": "not_configured",
            "chromadb": chromadb_status,
            "redis": "not_configured",
        },
        "patterns_loaded": len(PATTERNS),
        "learning_cases": learning_store.count_cases(),
        "note": "정확 매칭 + 의미 매칭(큐레이션 패턴 + 학습 케이스). LangChain/Redis 미구현.",
    }


# 에러 분석 엔드포인트
@app.post("/analyze", response_model=AnalysisResult)
async def analyze_error(request: AnalysisRequest):
    """에러 로그를 분석하고 해결책을 제안합니다.

    1. 정확 매칭 (`patterns/*.json`의 `match.all_of`)
    2. 실패 시 ChromaDB 의미 매칭 (사용 가능한 경우)
    3. 둘 다 실패 시 기본 응답
    """
    logger.info(f"분석 요청 수신: {request.framework} 프레임워크")

    # 1. 정확 매칭
    matched = match_pattern(request.error_log)
    if matched is not None:
        return AnalysisResult(**matched, match_method="exact")

    # 2. 의미 매칭 (ChromaDB) — 큐레이션 패턴 + 학습된 성공 케이스
    semantic = pattern_index.search(request.error_log)
    if semantic is not None:
        if learning_store.is_learned(semantic["id"]):
            # 학습 케이스는 큐레이션 패턴과 응답 구조가 다르다 — 별도로 변환
            return _learned_case_to_result(semantic)
        pattern = next((p for p in PATTERNS if p.get("id") == semantic["id"]), None)
        if pattern is not None:
            base = dict(pattern["result"])
            # 의미 매칭은 정확 매칭보다 신뢰도를 보수적으로 가중
            base["confidence"] = round(
                float(base.get("confidence", 0.5)) * semantic["similarity"], 2
            )
            return AnalysisResult(**base, match_method="semantic")

    # 3. 기본 응답
    return AnalysisResult(
        pattern_type="unknown",
        confidence=0.50,
        suggested_fixes=["로그 분석을 위해 더 많은 정보가 필요합니다"],
        similar_cases=[],
        estimated_time_saved="30 minutes",
        match_method="none",
    )


@app.get("/patterns")
async def list_patterns():
    """현재 로드된 패턴 목록을 반환합니다."""
    return {
        "count": len(PATTERNS),
        "semantic_index_ready": SEMANTIC_INDEX_READY,
        "patterns": [
            {
                "id": p.get("id"),
                "description": p.get("description"),
                "match": p.get("match"),
            }
            for p in PATTERNS
        ],
    }


class SearchRequest(BaseModel):
    query: str
    max_distance: float = 0.7


@app.post("/search")
async def semantic_search(request: SearchRequest):
    """ChromaDB 기반 패턴 의미 검색 (정확 매칭 없이 직접 호출)."""
    if not SEMANTIC_INDEX_READY:
        raise HTTPException(
            status_code=503, detail="ChromaDB 의미 검색이 비활성화돼 있습니다"
        )
    result = pattern_index.search(request.query, max_distance=request.max_distance)
    if result is None:
        return {"matched": False}
    pattern = next((p for p in PATTERNS if p.get("id") == result["id"]), None)
    return {
        "matched": True,
        "id": result["id"],
        "similarity": result["similarity"],
        "distance": result["distance"],
        "pattern": {
            "description": pattern.get("description") if pattern else None,
            "result": pattern.get("result") if pattern else None,
        },
    }


# 학습 엔드포인트
class LearnSuccessRequest(BaseModel):
    error_log: Optional[str] = None
    framework: Optional[str] = None
    project_config: Optional[Dict[str, Any]] = None
    fixes_applied: List[str] = []
    notes: Optional[str] = None


class AnalyzeFailureRequest(BaseModel):
    error_log: str
    framework: Optional[str] = None
    project_config: Optional[Dict[str, Any]] = None
    notes: Optional[str] = None


def _build_learned_document(req: LearnSuccessRequest) -> str:
    """학습 케이스를 ChromaDB 문서로 변환."""
    parts: List[str] = []
    if req.error_log:
        parts.append(req.error_log)
    if req.framework:
        parts.append(req.framework)
    parts.extend(req.fixes_applied or [])
    if req.notes:
        parts.append(req.notes)
    return " ".join(parts)


@app.post("/learn-success")
async def learn_from_success(req: LearnSuccessRequest):
    """성공한 배포 케이스를 학습합니다.

    SQLite에 저장하고, error_log가 있으면 ChromaDB에도 등록해
    다음 /analyze 호출의 의미 매칭에서 활용되도록 한다.
    """
    case_id = learning_store.record_case(
        case_type="success",
        error_log=req.error_log,
        framework=req.framework,
        project_config=req.project_config,
        fixes_applied=req.fixes_applied,
        notes=req.notes,
    )

    indexed = False
    if SEMANTIC_INDEX_READY and req.error_log:
        chroma_id = learning_store.make_chroma_id(case_id)
        document = _build_learned_document(req)
        indexed = pattern_index.add_document(chroma_id, document)

    return {
        "status": "learned",
        "case_id": case_id,
        "indexed": indexed,
        "timestamp": datetime.utcnow().isoformat(),
    }


@app.post("/analyze-failure")
async def analyze_failure(req: AnalyzeFailureRequest):
    """실패한 배포 케이스를 기록합니다.

    실패 케이스는 ChromaDB에 등록하지 않는다 (해결책이 없으므로
    유사 매칭 시 도움이 되지 않음). 오프라인 분석/리포트용으로 SQLite에만 저장.
    """
    case_id = learning_store.record_case(
        case_type="failure",
        error_log=req.error_log,
        framework=req.framework,
        project_config=req.project_config,
        fixes_applied=None,
        notes=req.notes,
    )
    return {
        "status": "analyzed",
        "case_id": case_id,
        "timestamp": datetime.utcnow().isoformat(),
    }


@app.get("/learning-cases")
async def get_learning_cases(case_type: Optional[str] = None, limit: int = 50):
    """저장된 학습 케이스를 최신순으로 반환합니다.

    Args:
        case_type: 'success' 또는 'failure'. 비우면 전체.
        limit: 최대 개수 (기본 50)
    """
    if case_type and case_type not in ("success", "failure"):
        raise HTTPException(
            status_code=400, detail="case_type은 'success' 또는 'failure'여야 합니다"
        )
    return {
        "counts": learning_store.count_cases(),
        "cases": learning_store.list_cases(case_type=case_type, limit=limit),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
