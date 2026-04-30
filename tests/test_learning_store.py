"""학습 스토어 (SQLite) 동작 검증."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def fresh_db(monkeypatch):
    """각 테스트마다 격리된 임시 SQLite DB 사용."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    monkeypatch.setenv("LEARNING_DB_PATH", db_path)

    # learning_store 모듈을 새로 로드해 새 DB_PATH가 반영되도록 함
    import importlib
    import learning_store

    importlib.reload(learning_store)
    yield learning_store

    try:
        os.unlink(db_path)
    except OSError:
        pass


def test_record_and_list_success_case(fresh_db):
    case_id = fresh_db.record_case(
        case_type="success",
        error_log="Cannot find module 'xyz'",
        framework="nextjs",
        project_config={"package_manager": "pnpm"},
        fixes_applied=["COPY --from=builder /app/node_modules/xyz ./node_modules/xyz"],
        notes="Prisma v7 의존성 패턴",
    )
    assert case_id > 0

    cases = fresh_db.list_cases(case_type="success")
    assert len(cases) == 1
    case = cases[0]
    assert case["type"] == "success"
    assert case["error_log"] == "Cannot find module 'xyz'"
    assert case["framework"] == "nextjs"
    assert case["project_config"] == {"package_manager": "pnpm"}
    assert "xyz" in case["fixes_applied"][0]


def test_record_failure_case(fresh_db):
    case_id = fresh_db.record_case(
        case_type="failure",
        error_log="OOM during build",
        framework="docker",
        project_config=None,
        fixes_applied=None,
        notes="배포 시 메모리 초과",
    )
    cases = fresh_db.list_cases(case_type="failure")
    assert len(cases) == 1
    assert cases[0]["id"] == case_id
    assert cases[0]["fixes_applied"] is None


def test_count_cases(fresh_db):
    fresh_db.record_case("success", "log A", None, None, None, None)
    fresh_db.record_case("success", "log B", None, None, None, None)
    fresh_db.record_case("failure", "log C", None, None, None, None)
    counts = fresh_db.count_cases()
    assert counts == {"success": 2, "failure": 1, "total": 3}


def test_invalid_case_type_rejected(fresh_db):
    with pytest.raises(ValueError):
        fresh_db.record_case("partial", None, None, None, None, None)


def test_list_filters_by_type(fresh_db):
    fresh_db.record_case("success", "s1", None, None, None, None)
    fresh_db.record_case("failure", "f1", None, None, None, None)
    fresh_db.record_case("success", "s2", None, None, None, None)
    successes = fresh_db.list_cases(case_type="success")
    failures = fresh_db.list_cases(case_type="failure")
    assert len(successes) == 2
    assert len(failures) == 1
    assert all(c["type"] == "success" for c in successes)
    assert failures[0]["error_log"] == "f1"


def test_chroma_id_helpers(fresh_db):
    cid = fresh_db.make_chroma_id(42)
    assert cid.startswith(fresh_db.LEARNED_PREFIX)
    assert fresh_db.is_learned(cid)
    assert not fresh_db.is_learned("prisma_dependency_chain_pure_rand")
