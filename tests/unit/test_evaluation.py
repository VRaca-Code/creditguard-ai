"""The evaluation runs every labelled case and measures detection; mock results are labelled as mock."""
from creditguard.evaluation import PACKAGE_CASES, run_evaluation

# Known, documented mock capability gap (docs/UAAS_CAPABILITY_MATRIX.md): the mock does not check undisclosed
# cross-document conflicts. This is a measured miss, not hidden; real UAAS must be evaluated separately.
KNOWN_MOCK_MISSES = {"SA-08"}


def test_evaluation_measures_every_case():
    r = run_evaluation()
    assert r["validator"]["mode"] == "mock" and "not UAAS" in r["validator"]["note"]
    assert not r["errors"]
    wrong = {c["case_id"] for c in r["cases"] if not c["correct"]}
    assert wrong == KNOWN_MOCK_MISSES
    assert r["false_alarms"] == []
    assert r["overall"]["cases"] == len(PACKAGE_CASES) + 16 + r["overall"]["true_negatives"]
    cats = set(r["by_category"])
    assert {"source_accuracy", "financial_calculations", "agent_tool_behaviour", "validation_integrity",
            "report_lifecycle", "negative_control"} <= cats
