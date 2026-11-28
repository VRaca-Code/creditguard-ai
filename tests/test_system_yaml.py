"""CI test: uaas/system.yaml must match the compiled graph and the tool registry."""
import re

import yaml

from conftest import ROOT
from creditguard.agents import build_graph
from creditguard.tools import build_registry
from creditguard.uaas_files import scenario_files, system_file

SYSTEM = yaml.safe_load((ROOT / "uaas/system.yaml").read_text())["systems"][0]


def test_checked_in_files_are_current():
    assert (ROOT / "uaas/system.yaml").read_text() == system_file(), "run scripts/generate_uaas_files.py"
    for name, text in scenario_files().items():
        assert (ROOT / "uaas/scenarios" / name).read_text() == text, f"{name} is stale"


def test_edges_match_compiled_graph():
    graph = build_graph()
    agents = set(graph.nodes)
    yaml_edges = {(e["source"], e["target"], e["kind"]) for e in SYSTEM["topology"]["edges"]
                  if e["source"] in agents and e["target"] in agents}
    assert yaml_edges == {(e.source, e.target, e.kind) for e in graph.edges}
    yaml_nodes = {n["id"] for n in SYSTEM["topology"]["nodes"] if n["kind"] == "agent"}
    assert yaml_nodes == agents


def test_permissions_match_registry():
    reg = build_registry()
    perms = reg.permissions()
    for n in SYSTEM["topology"]["nodes"]:
        if n["kind"] == "agent":
            assert sorted(n["permissions"]) == sorted(perms.get(n["id"], [])), n["id"]
    calls = {(e["source"], e["target"]) for e in SYSTEM["topology"]["edges"] if e["kind"] == "call"}
    assert calls == {(a, t) for a, ts in perms.items() for t in ts}


def test_required_args_are_the_input_schema():
    reg = build_registry()
    tools = SYSTEM["adapter"]["tools"]
    assert set(tools) == set(reg.tools)
    for tid, spec in tools.items():
        assert spec["required_args"] == reg.required_args(tid)
        for pattern in spec["required_args"].values():
            re.compile(pattern)
    assert tools["release_report"]["writes"] is True
    assert {"source": "human_reviewer", "target": "release_report", "kind": "approve"} in SYSTEM["topology"]["edges"]


def test_spec_examples_satisfy_required_args():
    tools = SYSTEM["adapter"]["tools"]
    assert re.fullmatch(tools["retrieve_document"]["required_args"]["document_id"], "atlas-fs-2025")
    assert re.fullmatch(tools["release_report"]["required_args"]["case_id"], "CASE-ATLAS-01")
    for v in ("2500000", "2000000"):
        assert re.fullmatch(tools["calculate_dscr"]["required_args"]["cash_flow_available"], v)
