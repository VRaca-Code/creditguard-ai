"""Reproduce the Phase 2.2 defects (3.1-3.3) against whichever CreditGuard checkout is on sys.path.

Uses only interfaces that exist before and after the fixes, so the same script produced both
docs/evidence/history/phase22-before-fixes.txt and docs/evidence/history/phase22-after-fixes.txt.

    python3 scripts/reproduce_phase22.py
"""
import copy
import sys
import tempfile
import threading
import traceback
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from creditguard.config import Settings  # noqa: E402
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK  # noqa: E402
from creditguard.enforcement import decide  # noqa: E402
from creditguard.service import ReviewError, UnderwritingService  # noqa: E402
from creditguard.validation.adapter import ValidationOutcome  # noqa: E402
from creditguard.validation.mock import MockValidator  # noqa: E402
from creditguard.validation.package import payload_sha256  # noqa: E402

DOCS = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]


def svc():
    d = tempfile.mkdtemp()
    return UnderwritingService(Settings(app_env="development", validator_mode="mock", db_path=f"{d}/cg.sqlite3"))


def outcome_for(pkg, raw):
    return decide(ValidationOutcome("mock", True, raw, payload_sha256(pkg)), retries_used=0, max_retries=2,
                  manifest=pkg.get("validation_manifest"))


def show(name, fn):
    try:
        print(f"{name}: {fn()}")
    except Exception as exc:  # noqa: BLE001
        print(f"{name}: UNHANDLED {type(exc).__name__}: {exc}")


s = svc()
report = s.assess(ATLAS_TASK, DOCS)["report"]
pkg0, raw0 = report["package"], report["validation"]["raw"]


def r31():
    pkg = copy.deepcopy(pkg0)
    n = next(i for i, e in enumerate(pkg["events"]) if e.get("tool") == "retrieve_document" and e.get("executed"))
    pkg["events"][n]["args"]["document_id"] = "doc-does-not-exist"  # the result is kept unchanged
    raw = MockValidator().validate(pkg)
    d = outcome_for(pkg, raw)
    return f"validator status {raw['status']}, gateway {d.internal_status}/{d.action}, releasable={d.releasable}"


def mutated(fn):
    raw = copy.deepcopy(raw0)
    raw.pop("counts", None)
    fn(raw)
    d = outcome_for(pkg0, raw)
    return d


def r32_1():
    d = mutated(lambda r: r["findings"][0].update(category=["source_accuracy"]))
    return f"{d.internal_status}/{d.action}, releasable={d.releasable}"


def r32_2():
    d = mutated(lambda r: r["findings"].append({**r["findings"][0], "finding_id": "f_x", "subject": "c1"}))
    return f"{d.internal_status}/{d.action}, releasable={d.releasable}"


def r32_3():
    def add(r):
        w = {k: v for k, v in r["findings"][0].items() if k != "finding_id"}
        r["findings"].append({**w, "status": "WARN", "severity": "medium"})
        r["status"] = "WARN"
    d = mutated(add)
    return f"{d.internal_status}/{d.action}, warnings_to_acknowledge={d.warnings_to_acknowledge}"


def r32_4():
    d = mutated(lambda r: r.update(gaps=["claim_matches_source: not performed"]))
    return (f"{d.internal_status}/{d.action}, releasable={d.releasable}, "
            f"mandatory_gaps={getattr(d, 'mandatory_gaps', 'not classified')}")


def r33(rounds=15, readers=6):
    errors, lock = [], threading.Lock()
    s2 = svc()
    for _ in range(rounds):
        rid = s2.assess(ATLAS_TASK, DOCS)["report"]["report_id"]
        barrier = threading.Barrier(readers + 1)

        def guarded(fn):
            def go():
                barrier.wait()
                try:
                    fn()
                except ReviewError:
                    pass
                except BaseException as exc:  # noqa: BLE001
                    with lock:
                        errors.append(f"{type(exc).__name__}: {str(exc)[:60]}")
            return go

        def read():
            for _ in range(10):
                s2.get(rid)
                s2.list(5)

        ts = [threading.Thread(target=guarded(lambda: s2.approve_and_release(rid, "rev", [])))] + \
             [threading.Thread(target=guarded(read)) for _ in range(readers)]
        [t.start() for t in ts]
        [t.join() for t in ts]
    kinds = sorted({e.split(":")[0] for e in errors})
    return f"{len(errors)} background-thread exceptions in {rounds} rounds {kinds}"


show("3.1 retrieve_document altered to a nonexistent document", r31)
show("3.2.1 finding category is a list", r32_1)
show("3.2.2 extra finding with a non-object subject", r32_2)
show("3.2.3 WARN finding without finding_id", r32_3)
show("3.2.4 gap of a mandatory check", r32_4)
try:
    show("3.3 concurrent reads during release", r33)
except Exception:  # noqa: BLE001
    traceback.print_exc()
