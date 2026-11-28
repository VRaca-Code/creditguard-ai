"""Run the labelled evaluation and write evaluation/results/<validator mode>-latest.json.

    python scripts/run_evaluation.py                 # the labelled mock (development)
    VALIDATOR_MODE=real UAAS_VALIDATE_URL=... UAAS_VALIDATE_TOKEN=... python scripts/run_evaluation.py --real
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from creditguard.config import Settings  # noqa: E402
from creditguard.evaluation import run_evaluation, write_results  # noqa: E402

settings = None
if "--real" in sys.argv:
    settings = Settings.from_env()
    settings.db_path = f"{tempfile.mkdtemp()}/eval.sqlite3"
    assert settings.validator_mode == "real", "set VALIDATOR_MODE=real for --real"
result = run_evaluation(settings)
path = write_results(result, ROOT / "evaluation" / "results")
print(json.dumps({k: result[k] for k in ("validator", "overall", "detection_rate", "missed", "false_alarms",
                                          "errors")}, indent=2))
print("wrote", path.relative_to(ROOT))
