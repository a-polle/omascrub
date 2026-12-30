#!/usr/bin/env python3
"""Check clean-mode against the running Hyprland with virtual keyboards.

Each scenario gets its own virtual keyboard, its own key and its own copy of the
script with another timer name, so they all run at the same time. A small
hyprctl wrapper shows the script only that keyboard, so the real one keeps
working. A temporary binding shows whether Hyprland still acts on the key.
Needs python-evdev and access to /dev/uinput.
"""
import json, os, pathlib, shutil, signal, subprocess, tempfile, threading, time
from evdev import UInput, ecodes as e

SOURCE = (pathlib.Path(__file__).resolve().parent.parent / "bin/clean-mode").read_text()
REAL = shutil.which("hyprctl")
UNIT_LINE = "unit=clean-mode-restore\n"
assert UNIT_LINE in SOURCE
results = []


def eval_lua(text):
    subprocess.run([REAL, "eval", text], check=True, stdout=subprocess.DEVNULL)


class Keyboard:
    def __init__(self, label, key, raw):
        self.label, self.key, self.raw = label, key, raw
        self.unit = f"clean-mode-test-{key}"

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.probe = self.dir / "probe"
        self.keys = UInput({e.EV_KEY: list(range(1, 195))}, name=self.raw, vendor=0x1234, product=0x5600 + self.key)
        time.sleep(1.5)
        # Hyprland's own spelling: lowercase, with dashes for spaces.
        self.name = self.raw.lower().replace(" ", "-")
        self.lua_name = self.name.replace("\\", "\\\\").replace('"', '\\"')
        (self.dir / "devices").write_text(json.dumps({"keyboards": [{"name": self.name}]}))
        self.script = self.dir / "clean-mode"
        self.script.write_text(SOURCE.replace(UNIT_LINE, f"unit={self.unit}\n"))
        wrapper = self.dir / "hyprctl"
        wrapper.write_text(f"""#!/bin/bash
[[ -e {self.dir}/broken && $1 == eval ]] && exit 7
[[ -e {self.dir}/hung && $1 == eval ]] && exec sleep 60
[[ $1 == devices ]] && exec cat {self.dir}/devices
exec {REAL} "$@"
""")
        self.script.chmod(0o755)
        wrapper.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{self.dir}:{os.environ['PATH']}")
        eval_lua(f'hl.bind("code:{self.key + 8}", hl.dsp.exec_cmd("touch {self.probe}"))')
        eval_lua(f'hl.device({{ name = "{self.lua_name}", kb_layout = "us" }})')
        time.sleep(0.3)
        self.check("keyboard works before", self.works())
        return self

    def __exit__(self, *_):
        subprocess.run(["systemctl", "--user", "stop", f"{self.unit}.timer"], stderr=subprocess.DEVNULL)
        eval_lua(f'hl.unbind("code:{self.key + 8}")')
        self.keys.close()
        self.tmp.cleanup()

    def check(self, what, ok):
        results.append(bool(ok))
        print("ok  " if ok else "FAIL", f"{self.label}: {what}", flush=True)

    def press(self, wait):
        """Press the key and report whether its binding ran within this time."""
        self.probe.unlink(missing_ok=True)
        for value in (1, 0):
            self.keys.write(e.EV_KEY, self.key, value)
            self.keys.syn()
            time.sleep(0.05)
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if self.probe.exists():
                return True
            time.sleep(0.02)
        return False

    def works(self):
        return self.press(3)  # a busy computer can take a moment

    def off(self):
        return not self.press(0.8)

    def layout(self):
        devices = json.loads(subprocess.check_output([REAL, "devices", "-j"]))["keyboards"]
        return next(k["layout"] for k in devices if k["name"] == self.name)

    def start(self, seconds):
        return subprocess.Popen([self.script, "keyboard", str(seconds)], env=self.env)

    def timer_active(self):
        return subprocess.run(["systemctl", "--user", "-q", "is-active", f"{self.unit}.timer"]).returncode == 0

    def timer_gone(self):
        for _ in range(30):
            if not self.timer_active():
                return True
            time.sleep(0.1)
        return False


def normal(k):
    k.check("has its own layout", k.layout() == "us")
    run = k.start(6)
    time.sleep(1.5)
    k.check("off while cleaning", k.off())
    k.check("a second run is refused", k.start(5).wait() == 1)
    k.check("the refused run did not turn it back on", k.off())
    eval_lua(f'hl.device({{ name = "{k.lua_name}", enabled = true }})')
    time.sleep(1.6)
    k.check("off again after something else turned it on", k.off())
    k.check("the run ends normally", run.wait(15) == 0)
    k.check("works after", k.works())
    k.check("its own layout is kept", k.layout() == "us")
    k.check("the timer is gone", k.timer_gone())


def stopped(k):
    run = k.start(60)
    time.sleep(1.5)
    k.check("off while cleaning", k.off())
    run.send_signal(signal.SIGTERM)
    run.wait(15)
    k.check("works again", k.works())
    k.check("the timer is gone", k.timer_gone())


def crashed(k):
    began = time.monotonic()
    run = k.start(3)
    time.sleep(1.5)
    run.kill()
    run.wait()
    k.check("still off", k.off())
    time.sleep(max(0, began + 7.5 - time.monotonic()))
    k.check("systemd turned it back on", k.works())
    k.check("the timer is gone", k.timer_gone())


def restore_fails(k):
    began = time.monotonic()
    run = k.start(2)
    time.sleep(1.2)
    (k.dir / "broken").touch()
    run.wait(15)
    k.check("the timer is kept", k.timer_active() or time.monotonic() - began > 5)
    (k.dir / "broken").unlink()
    time.sleep(max(0, began + 6.5 - time.monotonic()))
    k.check("and turns the keyboard back on", k.works())


def fault(kind):
    def scenario(k):
        eval_lua(f'hl.device({{ name = "{k.lua_name}", enabled = false }})')
        flag = k.dir / kind
        flag.touch()
        restore = subprocess.Popen([k.script, "--restore", k.name], env=k.env)
        time.sleep(4)
        k.check("restore keeps trying", restore.poll() is None and k.off())
        flag.unlink()
        k.check("and works once Hyprland answers", restore.wait(8) == 0 and k.works())
    return scenario


# F14 to F18 and F24, which Omarchy does not use on their own.
SCENARIOS = [
    ("normal run", e.KEY_F24, normal),
    ("script stopped", e.KEY_F14, stopped),
    ("script crashed", e.KEY_F15, crashed),
    ("turning on fails", e.KEY_F16, restore_fails),
    ("Hyprland broken", e.KEY_F17, fault("broken")),
    ("Hyprland hung", e.KEY_F18, fault("hung")),
]


def run(number, label, key, scenario):
    try:
        with Keyboard(label, key, f'Clean "mode" \\ test {number}') as k:
            scenario(k)
    except Exception as error:
        results.append(False)
        print("FAIL", f"{label}: {error!r}", flush=True)


threads = [threading.Thread(target=run, args=(i, *s)) for i, s in enumerate(SCENARIOS)]
for t in threads:
    t.start()
for t in threads:
    t.join()
print(f"{sum(results)} of {len(results)} checks passed")
raise SystemExit(not all(results))
