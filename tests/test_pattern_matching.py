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
