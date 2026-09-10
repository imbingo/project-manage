"""Launch the desktop app using this checkout's isolated environment."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
ENV = ROOT.parent / ".venv"
PYTHON = ENV / "Scripts" / "python.exe"


def prepare() -> Path:
    if sys.version_info < (3, 10):
        raise RuntimeError("Python 3.10 or newer is required.")
    if not PYTHON.exists():
        venv.EnvBuilder(with_pip=True).create(ENV)
    requirements = ROOT / "requirements.txt"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    stamp = ENV / ".project-manage-requirements"
    probe = subprocess.run([str(PYTHON), "-c", "import PySide6, openpyxl, pptx"], capture_output=True)
    if probe.returncode or not stamp.exists() or stamp.read_text() != digest:
        subprocess.run([str(PYTHON), "-m", "pip", "install", "-r", str(requirements)], check=True)
        subprocess.run([str(PYTHON), "-c", "import PySide6, openpyxl, pptx"], check=True)
        stamp.write_text(digest)
    return PYTHON


def main() -> int:
    try:
        python = prepare()
        if "--prepare" in sys.argv[1:]:
            return 0
        return subprocess.call([str(python), str(ROOT / "main.py"), *sys.argv[1:]], cwd=ROOT)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Unable to start Project Manage Local: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
