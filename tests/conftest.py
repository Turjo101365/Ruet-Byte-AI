import pytest

from app import compiler


@pytest.fixture(autouse=True)
def _private_rule_cache(tmp_path, monkeypatch):
    # tests compile throwaway rule texts; keep them out of the committed app/rule_cache.json
    monkeypatch.setattr(compiler, "CACHE_FILE", tmp_path / "rule_cache.json")
