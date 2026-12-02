"""
Runs scripts/verify_ctx_rd_01_live_acceptance.py unchanged, but writes its evidence to the folder given as argument
instead of the committed docs/development/CTX-RD-01-LIVE-ACCEPTANCE/ (old evidence must not be overwritten).
DATABASE_URL must already point at a disposable ephurin_test_* database (the script runs Alembic on it).

Usage: DATABASE_URL=postgresql+psycopg://.../ephurin_test_... python scripts/ai_run_ctx_rd_01.py <evidence-dir>
"""

import importlib
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve()
    name = urlsplit(os.environ.get("DATABASE_URL", "")).path.lstrip("/")
    if not name.startswith("ephurin_test_"):
        print(f"REFUSED: DATABASE_URL selects '{name}', not ephurin_test_*")
        sys.exit(3)
    old = Path(HERE).parent / "docs" / "development" / "CTX-RD-01-LIVE-ACCEPTANCE"
    existed = old.exists()
    module = importlib.import_module("verify_ctx_rd_01_live_acceptance")  # its import only mkdirs the old folder
    if not existed and old.exists() and not any(old.iterdir()):
        old.rmdir()
    target.mkdir(parents=True, exist_ok=True)
    module.EVIDENCE_DIR = target
    sys.exit(module.run_acceptance())
