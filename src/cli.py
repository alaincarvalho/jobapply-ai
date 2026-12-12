import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    args = [a.lower() for a in sys.argv[1:]]
    if not args or args == ["dashboard"]:
        sys.exit(
            subprocess.call(
                [sys.executable, "-m", "streamlit", "run", str(ROOT / "src" / "dashboard.py")],
                cwd=str(ROOT),
            )
        )
    print("Usage: jobapplyai dashboard")
    sys.exit(1)


if __name__ == "__main__":
    main()
