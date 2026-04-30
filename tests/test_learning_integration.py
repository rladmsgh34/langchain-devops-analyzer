"""학습 → 의미 매칭 통합 테스트.

/learn-success로 케이스를 등록하면 ChromaDB 인덱스에 추가되고,
이후 /analyze 호출에서 유사한 입력에 매칭되어야 한다.
"""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def client(tmp_path, monkeypatch):
    """격리된 SQLite + 인메모리 ChromaDB로 새 앱 인스턴스 생성."""
    monkeypatch.setenv("LEARNING_DB_PATH", str(tmp_path / "learn.db"))

    # main을 새로 로드해 깨끗한 PATTERNS / index 상태로 시작
    import importlib
    import learning_store
    import pattern_index
    import main

    importlib.reload(learning_store)
    importlib.reload(pattern_index)
    importlib.reload(main)

    if not main.SEMANTIC_INDEX_READY:
        pytest.skip("ChromaDB unavailable in this environment")

    return TestClient(main.app)


def test_learn_then_analyze_matches(client):
    """학습 등록 후 동일/유사 입력으로 /analyze 호출 시 학습 케이스가 매칭돼야 한다."""
    # 1. 학습 등록
    learn_resp = client.post(
        "/learn-success",
        json={
            "error_log": "Cannot find module 'something-very-specific-xyz123'",
            "framework": "nextjs",
            "project_config": {"build": "docker"},
            "fixes_applied": [
                "COPY --from=builder /app/node_modules/something-very-specific-xyz123 ./",
            ],
            "notes": "특이 의존성 누락 케이스",
        },
    )
    assert learn_resp.status_code == 200
    learn_data = learn_resp.json()
    assert learn_data["status"] == "learned"
    assert learn_data["indexed"] is True
    case_id = learn_data["case_id"]

    # 2. 동일/유사 입력으로 분석 — 학습 케이스가 매칭돼야 함
    analyze_resp = client.post(
        "/analyze",
        json={
            "error_log": "something-very-specific-xyz123 module not found",
            "framework": "nextjs",
            "project_config": {},
        },
    )
    assert analyze_resp.status_code == 200
    result = analyze_resp.json()
    assert result["pattern_type"] == "learned_success_case"
    assert result["match_method"] == "semantic"
    # similar_cases에 학습 케이스 ID가 포함돼야 함
    assert any(
        c.get("source") == "learned_case" and c.get("case_id") == case_id
        for c in result["similar_cases"]
    )


def test_learning_cases_endpoint(client):
    client.post(
        "/learn-success",
        json={
            "error_log": "log A",
            "framework": "django",
            "fixes_applied": ["pip install something"],
        },
    )
    client.post(
        "/analyze-failure",
        json={"error_log": "log B", "framework": "django"},
    )

    resp = client.get("/learning-cases")
    assert resp.status_code == 200
    data = resp.json()
    assert data["counts"]["success"] == 1
    assert data["counts"]["failure"] == 1
    assert len(data["cases"]) == 2

    success_only = client.get("/learning-cases?case_type=success").json()
    assert len(success_only["cases"]) == 1
    assert success_only["cases"][0]["type"] == "success"


def test_curated_pattern_still_wins_via_exact_match(client):
    """학습 케이스가 추가돼도 큐레이션 패턴의 정확 매칭이 우선해야 한다."""
    # 큐레이션 패턴과 비슷한 학습 케이스 등록
    client.post(
        "/learn-success",
        json={
            "error_log": "pure-rand 관련 학습 케이스",
            "framework": "nextjs",
            "fixes_applied": ["학습된 가짜 fix"],
        },
    )
    # 정확 매칭되는 입력
    resp = client.post(
        "/analyze",
        json={
            "error_log": "Cannot find module 'pure-rand'",
            "framework": "nextjs",
            "project_config": {},
        },
    )
    result = resp.json()
    assert result["match_method"] == "exact"
    assert result["pattern_type"] == "prisma_dependency_chain"
