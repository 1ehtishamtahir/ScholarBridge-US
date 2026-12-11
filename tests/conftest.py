from pathlib import Path
import pytest

from backend.db import Database


@pytest.fixture
def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "test_outreach.db")
    database.init_schema()
    return database
