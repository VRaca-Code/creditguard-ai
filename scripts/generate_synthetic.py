"""Write the synthetic companies' documents, XLSX models, CSV datasets and ground truth to samples/synthetic/."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from creditguard.synthetic import write_samples  # noqa: E402

for p in write_samples(ROOT / "samples" / "synthetic"):
    print("wrote", p.relative_to(ROOT))
