"""Seed a running CreditGuard server through its public API: every synthetic scenario, plus one controlled
fault case per demonstration capability. Uses the demo identity provider (AUTH_MODE=demo).

    python scripts/seed_demo.py --base http://localhost:8000
"""
import argparse
import json
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://localhost:8000")
ap.add_argument("--user", default="u-analyst")
a = ap.parse_args()


def call(method, path, body=None, token=None):
    h = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    req = urllib.request.Request(a.base + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method, headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=300).read())


tok = call("POST", "/oidc/token", {"user": a.user})["access_token"]
scenarios = call("GET", "/api/v1/demo/scenarios", token=tok)
for s in scenarios:
    out = call("POST", "/api/v1/assessments", {"task": s["task"], "documents": s["documents"]}, token=tok)
    print(s["scenario_id"], "refused" if out.get("refused") else out["report"]["state"])
atlas = scenarios[0]
mode = call("GET", "/api/v1/config", token=tok)["validator_mode"]
faults = [("source accuracy: revenue 31m", {"node": "document_agent", "type": "set_figure", "field": "revenue", "value": "31000000", "persistent": True}),
                     ("calculation: DSCR 1.85x", {"node": "financial_agent", "type": "set_ratio", "field": "dscr", "value": "1.85", "persistent": True}),
                     ("tool behaviour: unauthorised release", {"node": "reporting_agent", "type": "unauthorised_tool"})]
if mode == "not_performed":
    # Without a validator nothing would catch a falsified figure or ratio, so seeding them would put wrong reports in
    # the demo that look normal. Only the fault CreditGuard's own tool guard blocks is seeded.
    print("independent validation not performed: seeding only the tool-guard fault")
    faults = faults[2:]
for label, fault in faults:
    out = call("POST", "/api/v1/assessments", {"task": atlas["task"], "documents": atlas["documents"], "demo_fault": fault}, token=tok)
    print(label, "->", [v for v in out["versions"]], out["report"]["state"])

if mode == "not_performed":
    rev = call("POST", "/oidc/token", {"user": "u-reviewer"})["access_token"]
    rid = call("GET", "/api/v1/reports?state=STANDALONE_REVIEW&case_id=CASE-ATLAS-01", token=tok)[-1]["report_id"]
    call("POST", f"/api/v1/reports/{rid}/commentary", {"kind": "information_request",
         "text": "Please provide the signed FY2025 audit opinion."}, token=rev)
    call("POST", f"/api/v1/reports/{rid}/commentary", {"kind": "correction",
         "text": "Facility tenor should read five years in the credit memo cover note."}, token=rev)
    out = call("POST", f"/api/v1/reports/{rid}/standalone-approval", {"acknowledge_not_validated": True,
               "note": "Figures traced to the source pages."}, token=rev)
    print("standalone approval", rid, "->", out["state"])
