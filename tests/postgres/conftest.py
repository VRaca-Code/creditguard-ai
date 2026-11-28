import os

import pytest

from support import pgcluster


@pytest.fixture
def pg_url():
    why = pgcluster.unavailable()
    if why:
        if os.environ.get("CREDITGUARD_REQUIRE_POSTGRES") == "1":
            pytest.fail(f"PostgreSQL is required (CREDITGUARD_REQUIRE_POSTGRES=1): {why}")
        pytest.skip(f"BLOCKED: {why}")
    os.environ["PG_TESTS_ACTIVE"] = "1"
    yield pgcluster.fresh_url()
