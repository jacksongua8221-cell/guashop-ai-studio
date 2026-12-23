#!/usr/bin/env python3
"""Desktop workstation entrypoint for 瓜瓜带货大师 V1.0.0 (pythonw-safe)."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Under pythonw.exe on Windows, sys.stdout / sys.stderr are None — redirect safely so prints/loggers never crash!
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(DATA_DIR / "desktop-runtime.log", "a", encoding="utf-8")

# Discover sibling peer HF cache if present (without hardcoding non-ASCII paths if moved)
for sib in ROOT.parent.iterdir() if ROOT.parent.is_dir() else []:
    cand_hub = sib / "models" / "hub"
    if cand_hub.is_dir():
        os.environ.setdefault("HF_HOME", str(cand_hub))
        break
else:
    os.environ.setdefault("HF_HOME", str(ROOT / "models" / "hub"))

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("QT_LOGGING_RULES", "qt.webenginecontext.debug=false;qt.multimedia.*=false")


def _run() -> int:
    try:
        from guashop_app.desktop import main
        return main()
    except Exception as exc:
        err_log = DATA_DIR / "startup-crash.log"
        err_log.write_text(traceback.format_exc(), encoding="utf-8")
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, f"启动异常：{exc}\n详见：{err_log}", "瓜瓜带货大师", 0x10)
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(_run())
