"""Cross-platform local development launcher; never overwrites existing .env."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent


def run(args, **kwargs):
    subprocess.run(
        [str(a) for a in args], cwd=kwargs.pop("cwd", ROOT), check=True, **kwargs
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local", action="store_true", help="SQLite + native Python/Next dev servers"
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Create venv and install locked dependencies",
    )
    args = parser.parse_args()
    os.chdir(ROOT)
    if not (ROOT / ".env").exists():
        shutil.copyfile(ROOT / ".env.example", ROOT / ".env")
    if not args.local:
        run(["docker", "compose", "up", "--build"])
        return
    python = (
        ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Install Node.js 24 LTS and npm first.")
    if args.setup:
        if not python.exists():
            run([sys.executable, "-m", "venv", ROOT / ".venv"])
        run(
            [
                python,
                "-m",
                "pip",
                "install",
                "--require-hashes",
                "-r",
                "backend/requirements-dev.lock",
            ]
        )
        run(
            [
                python,
                "-m",
                "pip",
                "install",
                "--no-deps",
                "--no-build-isolation",
                "-e",
                "backend",
            ]
        )
        run(
            [npm, "ci", "--ignore-scripts"],
            cwd=ROOT / "frontend",
            env={**os.environ, "NEXT_TELEMETRY_DISABLED": "1"},
        )
    if not python.exists() or not (ROOT / "frontend/node_modules").exists():
        raise SystemExit("Run: python start_all.py --local --setup")
    env = {
        **os.environ,
        "DATABASE_URL": "sqlite:///" + (ROOT / "neuroroute.db").as_posix(),
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    run(
        [python, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"],
        env=env,
    )
    processes = []
    try:
        processes.append(
            subprocess.Popen(
                [
                    str(python),
                    "-m",
                    "uvicorn",
                    "neuroroute.api:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                ],
                cwd=ROOT,
                env=env,
            )
        )
        processes.append(
            subprocess.Popen([npm, "run", "dev"], cwd=ROOT / "frontend", env=env)
        )
        print(
            "NeuroRoute: http://localhost:3000 | API docs: http://localhost:8000/docs",
            flush=True,
        )
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        check=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                else:
                    process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    main()
