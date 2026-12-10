"""產生 macOS launchd plist 設定（僅輸出到 stdout，不安裝排程）。"""

import argparse
import plistlib
import sys
from pathlib import Path

LABEL = "com.aidaily.update"
DEFAULT_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def render_plist(project_dir: Path, python: Path) -> bytes:
    """回傳 launchd plist XML bytes。"""
    project_path = Path(project_dir)
    python_path = Path(python)
    log_path = str(project_path / "logs" / "update.log")
    payload = {
        "Label": LABEL,
        "ProgramArguments": [str(python_path), "-m", "cli.update"],
        "WorkingDirectory": str(project_path),
        "StartInterval": 1800,
        "RunAtLoad": True,
        "StandardOutPath": log_path,
        "StandardErrorPath": log_path,
        "EnvironmentVariables": {
            "PATH": DEFAULT_PATH,
        },
    }
    return plistlib.dumps(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="輸出 macOS launchd plist 設定")
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="專案根目錄",
    )
    parser.add_argument(
        "--python",
        type=Path,
        default=Path(sys.executable),
        help="Python 執行檔路徑",
    )
    args = parser.parse_args(argv)
    sys.stdout.write(render_plist(args.project_dir, args.python).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
