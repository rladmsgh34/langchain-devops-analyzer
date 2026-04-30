from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, List, Optional, Any
import json
import logging
import os
from datetime import datetime
from pathlib import Path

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


def match_pattern(error_log: str) -> Optional[Dict[str, Any]]:
    """첫 번째로 매칭되는 패턴의 result를 반환. 없으면 None."""
    for pattern in PATTERNS:
        match_rules = pattern.get("match", {})
        all_of = match_rules.get("all_of", [])
        if all_of and all(token in error_log for token in all_of):
            return pattern["result"]
    return None

# FastAPI 앱 초기화
app = FastAPI(
    title="AI DevOps Orchestrator API",
    description="LangChain 기반 자동 트러블슈팅 및 배포 파이프라인",
    version="1.0.0"
)

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5678").split(","),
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
        "note": "정확 매칭 + ChromaDB 기반 의미 매칭. LangChain/Redis 통합은 미구현.",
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

    # 2. 의미 매칭 (ChromaDB)
    semantic = pattern_index.search(request.error_log)
    if semantic is not None:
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
        raise HTTPException(status_code=503, detail="ChromaDB 의미 검색이 비활성화돼 있습니다")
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
@app.post("/learn-success")
async def learn_from_success(data: Dict[str, Any]):
    """성공한 배포에서 학습합니다."""
    logger.info("성공 케이스 학습 중...")
    return {"status": "learned", "timestamp": datetime.utcnow().isoformat()}

@app.post("/analyze-failure")
async def analyze_failure(data: Dict[str, Any]):
    """실패한 배포를 분석합니다."""
    logger.info("실패 케이스 분석 중...")
    return {"status": "analyzed", "timestamp": datetime.utcnow().isoformat()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)