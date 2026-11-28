"""Regenerate uaas/system.yaml and uaas/scenarios/*.yaml. Run after changing an agent, tool or permission."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from creditguard.uaas_files import write_all  # noqa: E402

for p in write_all():
    print("wrote", p)
