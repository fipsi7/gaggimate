#!/usr/bin/env python3
"""Display rotation regression checks in the desktop simulator (#1066).

Drives the real display firmware (env:display-sim) with --script and checks:
  taps     - at 45 degrees a tap hits the button where it is drawn, not where it would be unrotated
  gestures - a swipe up in the UI's frame opens the menu at any angle; a swipe left does not
  setting  - the API clamps displayRotationOffset and the value survives a restart
  tour     - screenshots of nine screens at several angles plus a contact sheet, for visual review

Usage: pio run -e display-sim && scripts/dev/sim-rotation-check.py [--out DIR] [--only taps,gestures,setting,tour]
Needs Pillow. Exit code 1 if any check fails. Each case runs in a fresh temporary state directory.
"""
import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:
    sys.exit("Pillow is required: pip install pillow")

REPO = Path(__file__).resolve().parents[2]
PROGRAM = REPO / ".pio/build/display-sim/program"
API = "http://localhost:8080/api/settings"
CENTER = 240  # 480x480 panel
BOOT_MS = 3000

# UI-frame positions (as at 0 degrees)
WELCOME_NEXT = (240, 450)
CHEVRON = (240, 455)  # opens the menu
GEAR = (400, 243)  # brew screen -> adjust profile
SCREEN_CENTER = (CENTER, CENTER)
TOUR = {
    "standby": [],
    "brew": [SCREEN_CENTER],
    "menu": [SCREEN_CENTER, CHEVRON],
    "steam": [SCREEN_CENTER, CHEVRON, (330, 145)],
    "water": [SCREEN_CENTER, CHEVRON, (335, 335)],
    "grind": [SCREEN_CENTER, CHEVRON, (145, 335)],
    "info": [SCREEN_CENTER, CHEVRON, SCREEN_CENTER],
    "adjust": [SCREEN_CENTER, GEAR],
    "brewing": [SCREEN_CENTER, (240, 370)],
}


def to_panel(angle, x, y):
    """UI-frame point -> physical panel point for a UI rotated clockwise by angle degrees."""
    t = math.radians(angle)
    dx, dy = x - CENTER, y - CENTER
    return round(CENTER + math.cos(t) * dx - math.sin(t) * dy), round(CENTER + math.sin(t) * dx + math.cos(t) * dy)


def taps(angle, points, settle_ms=1500):
    lines = []
    for x, y in points:
        lines += ["tap %d %d" % to_panel(angle, x, y), f"wait {settle_ms}"]
    return lines


def swipe(angle, start, delta, steps=8):
    (x, y), (dx, dy) = start, delta
    lines = ["down %d %d" % to_panel(angle, x, y)]
    for i in range(1, steps + 1):
        lines += ["wait 20", "move %d %d" % to_panel(angle, x + dx * i / steps, y + dy * i / steps)]
    return lines + ["up", "wait 1200"]


class Sim:
    """One simulator state directory; run() executes a script against it."""

    def __init__(self, seed):
        self.dir = Path(tempfile.mkdtemp(prefix="gm-sim-"))
        shutil.copytree(seed, self.dir / "sim_data")

    def run(self, lines, background=False):
        script = self.dir / "script.txt"
        script.write_text("\n".join(lines) + "\n")
        cmd = [str(PROGRAM), "--script", str(script)]
        if background:
            return subprocess.Popen(cmd, cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(cmd, cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=True)

    def shot(self, lines, name):
        path = self.dir / f"{name}.bmp"
        self.run(lines + [f"shot {path}"])
        return Image.open(path).convert("RGB")

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def boot_state(workdir, name, setup_done):
    """Boots once in a new directory to create the default state; returns its sim_data directory."""
    run_dir = workdir / name
    run_dir.mkdir()
    (run_dir / "script.txt").write_text(f"wait {BOOT_MS}\nquit\n")
    subprocess.run([str(PROGRAM), "--script", "script.txt"], cwd=run_dir, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=60, check=True)
    if setup_done:  # skip the welcome screen
        nvs = run_dir / "sim_data/nvs/controller.json"
        data = json.loads(nvs.read_text())
        data["setup_ok"] = "1"
        nvs.write_text(json.dumps(data))
    return run_dir / "sim_data"


def diff(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean)


class Report:
    def __init__(self):
        self.failures = 0

    def check(self, ok, what):
        print(("PASS " if ok else "FAIL ") + what, flush=True)
        self.failures += not ok


def check_taps(report, workdir):
    # The welcome screen (first boot) has a next button near the bottom edge, far from its rotated position at 45°.
    seed = boot_state(workdir, "first-boot", setup_done=False)
    angle = 45
    base = ["wait %d" % BOOT_MS, f"angle {angle}", "wait 500"]
    sim = Sim(seed)
    welcome = sim.shot(base, "welcome")
    sim.close()
    sim = Sim(seed)
    missed = sim.shot(base + ["tap %d %d" % WELCOME_NEXT, "wait 1000"], "missed")
    sim.close()
    sim = Sim(seed)
    hit = sim.shot(base + taps(angle, [WELCOME_NEXT], 1000), "hit")
    sim.close()
    report.check(diff(missed, welcome) < diff(hit, welcome), f"taps {angle}°: unrotated position misses, rotated one hits")


def check_gestures(report, seed):
    def screen(angle, extra):
        sim = Sim(seed)
        try:
            return sim.shot([f"angle {angle}", f"wait {BOOT_MS}"] + taps(angle, [SCREEN_CENTER, GEAR]) + extra, "s")
        finally:
            sim.close()

    for angle in (0, 30, 60, 90, 180, -90, -135):
        adjust = screen(angle, [])
        sim = Sim(seed)
        menu = sim.shot([f"angle {angle}", f"wait {BOOT_MS}"] + taps(angle, [SCREEN_CENTER, CHEVRON]), "menu")
        sim.close()
        up = screen(angle, swipe(angle, (400, 300), (0, -150)))
        report.check(diff(up, menu) < diff(up, adjust), f"gestures {angle}°: swipe up opens the menu")
        if angle == 90:
            left = screen(angle, swipe(angle, (400, 300), (-150, 0)))
            report.check(diff(left, adjust) < diff(left, menu), f"gestures {angle}°: swipe left does not")


def api_get():
    with urllib.request.urlopen(API, timeout=5) as r:
        return json.load(r)["displayRotationOffset"]


def api_post(value):
    data = urllib.parse.urlencode({"displayRotationOffset": value}).encode()
    urllib.request.urlopen(urllib.request.Request(API, data=data), timeout=5).read()


def wait_for_api(timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        try:
            return api_get()
        except OSError:
            time.sleep(0.3)
    raise RuntimeError("simulator web server did not come up on port 8080")


def check_setting(report, seed):
    sim = Sim(seed)
    try:
        proc = sim.run(["wait 15000"], background=True)
        try:
            report.check(wait_for_api() == 0, "setting: defaults to 0 when not stored")
            for sent, expected in (("7", 7), ("999", 180), ("-500", -180), ("abc", 0), ("1e2", 100), ("nan", -180), ("12", 12)):
                api_post(sent)
                report.check(api_get() == expected, f"setting: POST {sent} -> {expected}")
            time.sleep(3)  # the sim flushes settings every 2 s
        finally:
            proc.terminate()
            proc.wait()
        proc = sim.run(["wait 8000"], background=True)
        try:
            report.check(wait_for_api() == 12, "setting: 12 survives a restart")
        finally:
            proc.terminate()
            proc.wait()
    finally:
        sim.close()


def tour(seed, out, angles=(0, 5, -5, 45)):
    rows = []
    for angle in angles:
        row = []
        for name, points in TOUR.items():
            sim = Sim(seed)
            wait = ["wait 8000"] if name == "brewing" else []
            img = sim.shot([f"angle {angle}", f"wait {BOOT_MS}"] + taps(angle, points) + wait, name)
            sim.close()
            img.save(out / f"tour-{angle}deg-{name}.png")
            row.append(img)
        rows.append(row)
    w, h = rows[0][0].size
    sheet = Image.new("RGB", (w * len(rows[0]), h * len(rows)))
    for r, row in enumerate(rows):
        for c, img in enumerate(row):
            sheet.paste(img, (c * w, r * h))
    sheet.resize((sheet.width // 3, sheet.height // 3)).save(out / "tour-sheet.png")
    print(f"tour: screenshots in {out} (review tour-sheet.png)")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="directory for screenshots (default: a new temporary one)")
    parser.add_argument("--only", default="taps,gestures,setting,tour", help="comma-separated subset to run")
    args = parser.parse_args()
    if not PROGRAM.exists():
        sys.exit(f"{PROGRAM} not found: run 'pio run -e display-sim' first")
    out = args.out or Path(tempfile.mkdtemp(prefix="gm-rotation-"))
    out.mkdir(parents=True, exist_ok=True)
    only = set(args.only.split(","))

    report = Report()
    with tempfile.TemporaryDirectory(prefix="gm-seed-") as tmp:
        workdir = Path(tmp)
        seed = boot_state(workdir, "seed", setup_done=True)
        if "taps" in only:
            check_taps(report, workdir)
        if "gestures" in only:
            check_gestures(report, seed)
        if "setting" in only:
            check_setting(report, seed)
        if "tour" in only:
            tour(seed, out)
    print(f"{report.failures} failure(s)")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())
