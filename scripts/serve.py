"""Start the backend (:8000) and the dashboard (:5173) and keep both running; stop both if either exits.
Same job as run.sh, but without bash: the launch agent runs this with the project's Python, which is
the program macOS has to allow into ~/Documents (see SETUP.md)."""
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    node = shutil.which("node") or "/opt/homebrew/bin/node"
    vite = ROOT / "frontend" / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.exists():
        print("Not set up yet. See SETUP.md.", file=sys.stderr)
        return 1
    procs = [
        subprocess.Popen([sys.executable, "-m", "mytrader", *sys.argv[1:]], cwd=ROOT / "backend"),
        subprocess.Popen([node, str(vite), "--strictPort"], cwd=ROOT / "frontend"),
    ]
    if Path("/usr/bin/caffeinate").exists():  # keep the Mac awake while this runs
        subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])

    def stop(*_):
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print("myTrader: http://localhost:5173", flush=True)
    while all(p.poll() is None for p in procs):
        time.sleep(1)
    print("A process exited; stopping.", file=sys.stderr, flush=True)
    for p in procs:
        if p.poll() is None:
            p.terminate()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
