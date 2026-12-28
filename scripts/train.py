"""
Train FrameDoom's bottleneck classifier and save it to models/.

Usage (from project root):
    set PYTHONPATH=src          # Windows
    python scripts/train.py

By default it trains on the synthetic generator (no external data needed).
Once a real GPU-telemetry CSV is in data/raw/, point --csv at it.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# allow "python scripts/train.py" without installing the package
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from framedoom.ml.dataset import load_real_csv, make_synthetic  # noqa: E402
from framedoom.ml.model import BottleneckClassifier  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--csv", default=None,
                   help="optional real telemetry CSV (else synthetic)")
    p.add_argument("--n", type=int, default=30000,
                   help="synthetic sample count")
    p.add_argument("--out", default=str(ROOT / "models"))
    args = p.parse_args()

    if args.csv:
        print(f"Loading real data from {args.csv} ...")
        ds = load_real_csv(args.csv)
    else:
        print(f"Generating {args.n} synthetic samples ...")
        ds = make_synthetic(n=args.n)

    print(f"Dataset: X={ds.X.shape}, classes={ds.label_names}")

    clf = BottleneckClassifier()
    print("Training gradient-boosted classifier ...")
    rep = clf.train(ds)

    print("\n=== RESULTS ===")
    print(f"Test accuracy: {rep.accuracy*100:.1f}%  "
          f"(train={rep.n_train}, test={rep.n_test})")
    print(rep.report)

    path = clf.save(args.out)
    print(f"Saved model -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
