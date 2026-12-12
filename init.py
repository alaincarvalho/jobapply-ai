#!/usr/bin/env python3
"""
One-Command Python Bootstrap Script (init.py) for UK QA Auto-Apply Pipeline.
- Creates .venv if missing
- Installs requirements.txt into .venv
- Installs Playwright Chromium browser
- Seeds .env, profile.json, and master CV markdown templates if they don't exist yet.
"""

import os
import sys
import subprocess
from pathlib import Path

def main():
    root = Path(__file__).parent.resolve()
    print("🚀 Initializing UK QA Auto-Apply Pipeline environment...")

    # 1. Create .venv if not exists
    venv_dir = root / ".venv"
    if not venv_dir.exists():
        print("📦 Creating virtual environment (.venv)...")
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
    else:
        print("✅ Virtual environment (.venv) already exists.")

    # Determine python and pip binaries inside venv
    if os.name == "nt":
        pip_path = venv_dir / "Scripts" / "pip.exe"
        python_path = venv_dir / "Scripts" / "python.exe"
    else:
        pip_path = venv_dir / "bin" / "pip"
        python_path = venv_dir / "bin" / "python"

    # 2. Upgrade pip & install requirements
    print("📥 Installing requirements from requirements.txt...")
    subprocess.run([str(python_path), "-m", "pip", "install", "--upgrade", "pip"], check=True)
    reqs = root / "requirements.txt"
    if reqs.exists():
        subprocess.run([str(pip_path), "install", "-r", str(reqs)], check=True)

    # 3. Install Playwright Chromium
    print("🌐 Installing Playwright Chromium browser...")
    subprocess.run([str(python_path), "-m", "playwright", "install", "chromium"], check=True)

    # Create global CLI wrapper (`jobapplyai dashboard`) without needing setuptools
    if os.name != "nt":
        _cli_bin = (venv_dir / "bin" / "jobapplyai").resolve()
        _v_py = (venv_dir / "bin" / "python").resolve()
        _src_dir = (Path(__file__).resolve().parent / "src").resolve()
        _cli_bin.write_text(
            f"#!{_v_py}\nimport sys\nsys.path.insert(0, {str(_src_dir)!r})\nfrom cli import main\nif __name__ == '__main__':\n    main()\n",
            encoding="utf-8",
        )
        _cli_bin.chmod(0o755)
        _lbin = Path.home() / ".local" / "bin"
        _lbin.mkdir(parents=True, exist_ok=True)
        _t = _lbin / "jobapplyai"
        if _t.exists() or _t.is_symlink():
            _t.unlink()
        _t.symlink_to(_cli_bin)

    # 4. Seed example templates if targets do not exist
    env_file = root / ".env"
    env_example = root / ".env.example"
    if not env_file.exists() and env_example.exists():
        env_file.write_text(env_example.read_text(encoding="utf-8"), encoding="utf-8")
        print("🌱 Created .env from .env.example")

    profile_file = root / "profile.json"
    profile_example = root / "profile.example.json"
    if not profile_file.exists() and profile_example.exists():
        profile_file.write_text(profile_example.read_text(encoding="utf-8"), encoding="utf-8")
        print("🌱 Created profile.json from profile.example.json")

    profiles_dir = root / "profiles"
    profiles_dir.mkdir(exist_ok=True)
    
    senior_md = profiles_dir / "master_cv_senior.md"
    senior_ex = profiles_dir / "master_cv_senior.example.md"
    if not senior_md.exists() and senior_ex.exists():
        senior_md.write_text(senior_ex.read_text(encoding="utf-8"), encoding="utf-8")
        print("🌱 Created profiles/master_cv_senior.md from template")

    mid_md = profiles_dir / "master_cv_mid.md"
    mid_ex = profiles_dir / "profiles/master_cv_mid.example.md"
    if not mid_md.exists() and mid_ex.exists():
        mid_md.write_text(mid_ex.read_text(encoding="utf-8"), encoding="utf-8")
        print("🌱 Created profiles/master_cv_mid.md from template")

    print("\n✨ Initialization completed successfully!")
    print("=" * 60)
    print("To launch your application:")
    if os.name == "nt":
        print("  1. .venv\\Scripts\\activate")
    else:
        print("  1. source .venv/bin/activate")
    print("  2. streamlit run src/dashboard.py")
    print("=" * 60)

if __name__ == "__main__":
    main()
