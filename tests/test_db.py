import pytest


def test_schema_creates_all_required_tables(db):
    tables = db.list_tables()
    for name in (
        "universities",
        "professors",
        "papers",
        "student_profile",
        "email_drafts",
        "api_cache",
        "app_settings",
    ):
        assert name in tables


def test_cache_roundtrip_and_expiry(db):
    db.set_cache("openalex:test", {"ok": True, "items": [1, 2]}, ttl_seconds=60)
    assert db.get_cache("openalex:test") == {"ok": True, "items": [1, 2]}

    db.set_cache("openalex:expired", {"old": True}, ttl_seconds=-1)
    assert db.get_cache("openalex:expired") is None

    removed = db.clear_expired_cache()
    assert removed >= 1
    stats = db.cache_stats()
    assert stats["active_entries"] == 1


def test_student_profile_and_settings_persist(db):
    saved = db.save_student_profile(
        {
            "full_name": "Ali Khan",
            "email": "ali@example.edu",
            "target_degree": "PhD",
            "target_term": "Fall 2027",
            "skills": "PyTorch, CUDA",
        }
    )
    assert saved["full_name"] == "Ali Khan"
    loaded = db.get_student_profile()
    assert loaded["target_degree"] == "PhD"
    assert loaded["skills"] == "PyTorch, CUDA"

    db.set_setting("openalex_api_key", "test-key-123")
    assert db.get_setting("openalex_api_key") == "test-key-123"
    db.set_setting("openalex_api_key", None)
    assert db.get_setting("openalex_api_key") is None
