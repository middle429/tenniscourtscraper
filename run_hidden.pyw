"""タスクスケジューラ用: run.ps1 をコンソールウィンドウを出さずに実行する(pythonw.exe で起動)。"""
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "run.ps1"

result = subprocess.run(
    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT)],
    stdin=subprocess.DEVNULL,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
    creationflags=subprocess.CREATE_NO_WINDOW,
    check=False,
)
sys.exit(result.returncode)
