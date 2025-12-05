# watch_reports.py — watches training/, games/, positions/ and rebuilds reports
# Run: python watch_reports.py .

import sys, time, subprocess
from pathlib import Path
from threading import Timer
from watchdog.observers import Observer
from watchdog.events import PatternMatchingEventHandler

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
TRAINING = ROOT / "training"
GAMES = ROOT / "games"
POSITIONS = ROOT / "positions"
TARGETS = [TRAINING, GAMES, POSITIONS]

# debounce rebuilds to avoid multiple rapid triggers
class Debouncer:
    def __init__(self, wait=5):
        self.wait = wait
        self.t = None
    def call(self, fn):
        if self.t: self.t.cancel()
        self.t = Timer(self.wait, fn)
        self.t.start()

debounce = Debouncer(wait=5)

def rebuild():
    print("\n[watch] Change detected → rebuilding reports…")
    # Call your main script; it handles caching + auto-archiving + reports/
    cmd = ["python", str(ROOT / "futbolData.py"), str(ROOT)]
    try:
        subprocess.run(cmd, check=True)
        print("[watch] ✅ Rebuild complete.")
    except subprocess.CalledProcessError as e:
        print(f"[watch] ❌ Rebuild failed: {e}")

class Handler(PatternMatchingEventHandler):
    def __init__(self):
        pats = ["*.csv", "*.xlsx", "*.xls"]  # raw + positions
        super().__init__(patterns=pats, ignore_directories=False, case_sensitive=False)
    def on_created(self, event): debounce.call(rebuild)
    def on_modified(self, event): debounce.call(rebuild)
    def on_moved(self, event): debounce.call(rebuild)

def main():
    print(f"[watch] Root: {ROOT}")
    for p in TARGETS:
        p.mkdir(exist_ok=True)
        print(f"[watch] Watching: {p}")
    obs = Observer()
    h = Handler()
    for p in TARGETS:
        obs.schedule(h, str(p), recursive=True)
    obs.start()
    try:
        rebuild()  # initial build on start
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        obs.stop()
    obs.join()

if __name__ == "__main__":
    main()
