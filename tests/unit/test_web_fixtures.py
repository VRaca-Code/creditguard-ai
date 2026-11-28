"""The frontend's committed topology fixture must equal what the backend serves."""
import json
from pathlib import Path

from creditguard.orchestration.topology import topology

FIXTURE = Path(__file__).resolve().parents[2] / "web" / "tests" / "unit" / "topology.fixture.json"


def test_web_topology_fixture_is_current():
    assert json.loads(FIXTURE.read_text()) == json.loads(json.dumps(topology())), \
        "regenerate web/tests/unit/topology.fixture.json from creditguard.orchestration.topology.topology()"
