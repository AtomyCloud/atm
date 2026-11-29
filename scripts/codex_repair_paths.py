#!/usr/bin/env python3
"""Compatibility entry point for the repair engine bundled with Backup & Restore."""

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/backup_restore"))
from codex_paths import main


if __name__ == "__main__":
    sys.exit(main())
