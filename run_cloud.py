"""Runs the desk on GitHub Actions.

Each run trades for RUN_MINUTES, writes the dashboard data to docs/state.json,
saves the desk to data/desk_state.json and pushes both back to the repo every
few minutes. The next scheduled run picks up from the saved state.
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time

from engine import Desk

RUN_MINUTES = float(os.environ.get("RUN_MINUTES", "340"))
PUSH_EVERY_SEC = int(os.environ.get("PUSH_EVERY_SEC", "300"))
STATE = "data/desk_state.json"
PAGE = "docs/state.json"
PUSH = "--no-push" not in sys.argv


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def publish(desk, final=False):
    desk.save(STATE)
    with open(PAGE, "w") as f:
        json.dump(desk.state(), f)
    if not PUSH:
        return
    git("add", STATE, PAGE)
    msg = f"desk: ${desk.balance:,.2f} · {len(desk.closed)} trades" + (" · run end" if final else "")
    if git("commit", "-m", msg).returncode != 0:
        return
    for _ in range(3):
        if git("push").returncode == 0:
            return
        git("pull", "--rebase", "-X", "ours")
    print("push failed")


def main():
    os.makedirs("docs", exist_ok=True)
    os.makedirs("data", exist_ok=True)
    shutil.copy("dashboard.html", "docs/index.html")
    desk = Desk(demo="--demo" in sys.argv)
    desk.load(STATE)
    threading.Thread(target=desk.run, daemon=True).start()
    end = time.time() + RUN_MINUTES * 60
    last = 0
    while time.time() < end:
        time.sleep(15)
        if time.time() - last >= PUSH_EVERY_SEC:
            publish(desk)
            last = time.time()
            print(f"{time.strftime('%H:%M:%S')} balance ${desk.balance:,.2f} trades {len(desk.closed)} "
                  f"open {len(desk.positions)} {desk.error}", flush=True)
    publish(desk, final=True)


if __name__ == "__main__":
    main()
