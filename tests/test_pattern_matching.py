"""패턴 매칭 동작 검증 테스트.

실행: `python -m pytest tests/ -v`
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def test_exact_match_pure_rand():
    from main import match_pattern

    result = match_pattern("Cannot find module 'pure-rand'")
    assert result is not None
    assert result["pattern_type"] == "prisma_dependency_chain"


def test_exact_match_graceful_fs():
    from main import match_pattern

    result = match_pattern("Cannot find module 'graceful-fs'")
    assert result is not None
    assert result["pattern_type"] == "filesystem_dependency"


def test_exact_match_no_match():
    from main import match_pattern

    result = match_pattern("Some random unrelated error")
    assert result is None


def test_semantic_match_pure_rand_variant():
    """정확 토큰 없이도 의미 기반으로 매칭되어야 한다."""
    import pattern_index
    from main import PATTERNS, SEMANTIC_INDEX_READY

    if not SEMANTIC_INDEX_READY:
        import pytest

        pytest.skip("ChromaDB unavailable in this environment")

    result = pattern_index.search("prisma random number module is missing")
    assert result is not None
    assert "pure_rand" in result["id"]


def test_semantic_match_unrelated_returns_none():
    import pattern_index
    from main import SEMANTIC_INDEX_READY

    if not SEMANTIC_INDEX_READY:
        import pytest

        pytest.skip("ChromaDB unavailable in this environment")

    result = pattern_index.search("my dog ate my homework")
    assert result is None


def test_patterns_loaded():
    from main import PATTERNS

    ids = {p["id"] for p in PATTERNS}
    assert "prisma_dependency_chain_pure_rand" in ids
    assert "filesystem_dependency_graceful_fs" in ids
    assert "prisma_config_dynamic_import_chain" in ids
    assert "zeptomatch_dependency_chain" in ids
    assert "nextjs_standalone_dynamic_import_meta_pattern" in ids


def test_exact_match_c12_pattern():
    """gwangcheon-shop 2026-04-28 실패 클래스 — c12 누락이 정확 매칭돼야 한다."""
    from main import match_pattern

    error_log = (
        "Unknown error during config file loading: Error [ERR_MODULE_NOT_FOUND]: "
        "Cannot find package 'c12' imported from /app/node_modules/@prisma/config/dist/index.js"
    )
    result = match_pattern(error_log)
    assert result is not None
    assert result["pattern_type"] == "prisma_config_dynamic_import"
    # 근본 해결책이 첫 번째 fix로 제시되어야 한다
    assert "outputFileTracingIncludes" in result["suggested_fixes"][0]


def test_exact_match_zeptomatch_chain():
    from main import match_pattern

    result = match_pattern("Error: Cannot find module 'graphmatch'")
    assert result is not None
    assert result["pattern_type"] == "prisma_dev_zeptomatch_chain"


def test_semantic_match_korean_query():
    """다국어 임베딩 모델 덕분에 한국어 쿼리도 매칭되어야 한다."""
    import pattern_index
    from main import SEMANTIC_INDEX_READY

    if not SEMANTIC_INDEX_READY:
        import pytest

        pytest.skip("ChromaDB unavailable in this environment")

    # 패턴의 토큰("graceful-fs")을 포함하면 한국어 문맥에서도 매칭돼야 한다
    result = pattern_index.search("graceful-fs 모듈을 찾을 수 없습니다")
    assert result is not None
    assert "graceful_fs" in result["id"]


def test_semantic_match_korean_unrelated_returns_none():
    """무관한 한국어 입력은 매칭되지 않아야 한다."""
    import pattern_index
    from main import SEMANTIC_INDEX_READY

    if not SEMANTIC_INDEX_READY:
        import pytest

        pytest.skip("ChromaDB unavailable in this environment")

    result = pattern_index.search("오늘 점심 뭐 먹지")
    assert result is None
