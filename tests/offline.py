#!/usr/bin/env python3
"""Check clean-mode and menu without touching any real device.

Hyprland, systemd and the Omarchy menus are replaced by small stand-ins that
write down what they were asked to do. Every case gets its own home folder, so
all cases run at the same time.
"""
import json, os, pathlib, re, shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor

BIN = pathlib.Path(__file__).resolve().parent.parent / "bin"
LAPTOP = {
    "keyboards": [{"name": "kb-one"}, {"name": 'odd "name" \\ kb'}, {"name": "hl-virtual-keyboard-x"}],
    "mice": [{"name": "acme-touchpad"}, {"name": "acme-mouse"}, {"name": "usb-mouse"}],
    "touch": [{"name": "acme-screen"}],
    "tablets": [],
}
# As reported for an HP EliteBook 840 G8: a touchpad and two pointing sticks with
# one name, so Hyprland numbers them.
ELITEBOOK = {
    "keyboards": [{"name": "kb-one"}],
    "mice": [{"name": "syna30bd:00-06cb:ce08"}, {"name": "syna30bd:00-06cb:ce08-1"},
             {"name": "syna30bd:00-06cb:ce08-2"}, {"name": "usb-mouse"}],
    "touch": [], "tablets": [],
}
ELITEBOOK_UDEV = [("SYNA30BD:00 06CB:CE08", kind) for kind in ("POINTINGSTICK", "TOUCHPAD", "POINTINGSTICK")]
THINKPAD = {
    "keyboards": [{"name": "kb-one"}],
    "mice": [{"name": "tpps/2-elan-trackpoint"}, {"name": "synps/2-synaptics-touchpad"}, {"name": "usb-mouse"}],
    "touch": [], "tablets": [],
}
THINKPAD_UDEV = [("TPPS/2 Elan TrackPoint", "POINTINGSTICK"), ("SynPS/2 Synaptics TouchPad", "TOUCHPAD"), ("USB Mouse", "MOUSE")]
DESKTOP = {"keyboards": [{"name": "kb-one"}], "mice": [{"name": "usb-mouse"}], "touch": [], "tablets": []}
STUBS = {
    "hyprctl": """if [[ $1 == devices ]]; then cat "$T/devices"; exit; fi
printf '%s\\n' "$2" >>"$T/eval"
[[ -e $T/refuse && $2 == *"enabled = false"* ]] && { echo error; exit; }
echo ok""",
    "systemd-run": """printf '%s\\n' "$@" >>"$T/timer"; [[ ! -e $T/busy ]]""",
    "systemctl": """echo "$*" >>"$T/systemctl" """,
    "omarchy-osd": """echo "$*" >>"$T/osd" """,
    "omarchy-shell": """printf '%s\\n' "${@: -1}" >>"$T/countdown" """,
    "udevadm": """cat "${@: -1}/udev" """,
    "omarchy-menu-select": """printf '%s\\n' "$@" >>"$T/menus"
answer=$(head -1 "$T/answers"); sed -i 1d "$T/answers"
[[ -n $answer ]] || exit 1
printf '%s\\n' "$answer" """,
}


class Case:
    def __init__(self, devices=LAPTOP, folder="bin", udev=()):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = pathlib.Path(self.tmp.name)
        self.home = self.t / "home"
        self.toggles = self.home / ".local/state/omarchy/toggles/hypr"
        self.toggles.mkdir(parents=True)
        shutil.copytree(BIN, self.t / folder)
        self.bin = self.t / folder
        stubs = self.t / "stubs"
        stubs.mkdir()
        for name, body in STUBS.items():
            (stubs / name).write_text("#!/bin/bash\n" + body + "\n")
            (stubs / name).chmod(0o755)
        (self.t / "devices").write_text(json.dumps(devices))
        inputs = self.t / "input"
        for number, (name, kind) in enumerate(udev):
            event = inputs / f"event{number}"
            (event / "device").mkdir(parents=True)
            (event / "device/name").write_text(name + "\n")
            (event / "udev").write_text(f"ID_INPUT=1\nID_INPUT_{kind}=1\n")
        # The same variable points Omarchy's own touchpad check to these devices.
        self.env = dict(os.environ, T=str(self.t), HOME=str(self.home), PATH=f"{stubs}:{os.environ['PATH']}",
                        OMARCHY_INPUT_CLASS_PATH=str(inputs))

    def run(self, *args, script="clean-mode"):
        return subprocess.run([self.bin / script, *args], env=self.env, capture_output=True, text=True, timeout=30)

    def read(self, name):
        path = self.t / name
        return path.read_text() if path.exists() else ""

    def names(self, enabled):
        """The devices that were switched, in every call that did so."""
        calls = [l for l in self.read("eval").splitlines() if f"enabled = {enabled}" in l]
        return [re.findall(r'name = "((?:\\.|[^"\\])*)"', l) for l in calls]


ODD = 'odd \\"name\\" \\\\ kb'
KEYBOARDS = ["kb-one", ODD]
PAD = ["acme-touchpad", "acme-mouse"]
SCREEN = ["acme-screen"]
STICKS = ["syna30bd:00-06cb:ce08", "syna30bd:00-06cb:ce08-1", "syna30bd:00-06cb:ce08-2"]


def switches(what, expected, devices=LAPTOP, off=(), udev=()):
    c = Case(devices, udev=udev)
    for name in off:
        (c.toggles / f"{name}-disabled-name").write_text(off[name] if isinstance(off, dict) else "x")
    r = c.run(what, "1")
    offs, ons = c.names("false"), c.names("true")
    return r.returncode == 0 and offs and all(x == expected for x in offs) and ons == [expected] \
        and "--on-active=4" in c.read("timer") and "stop clean-mode-restore.timer" in c.read("systemctl") \
        and "All clean" in c.read("osd")


def nothing_to_do():
    c = Case()
    (c.toggles / "touchpad-disabled-name").write_text("x")
    r = c.run("touchpad", "1")
    return r.returncode == 1 and not c.read("eval") and not c.read("timer") and "Nothing to turn off" in c.read("osd")


def menu_choice(answers, devices=LAPTOP):
    c = Case(devices)
    (c.t / "answers").write_text("\n".join(answers) + "\n")
    return c, c.run


def chosen_time(label, seconds):
    c, run = menu_choice(["Keyboard", label])
    (c.t / "busy").touch()  # stop before the wait, the timer already shows the time
    run()
    return f"--on-active={seconds + 3}" in c.read("timer")


def cancelled(answers):
    c, run = menu_choice(answers)
    return run().returncode == 0 and not c.read("eval") and not c.read("timer")


def offered(devices, wanted):
    c, run = menu_choice([""], devices)
    run()
    return re.findall(r"(Everything|Keyboard|Touchpad|Touchscreen)", c.read("menus")) == wanted


def busy():
    c = Case()
    (c.t / "busy").touch()
    return c.run("everything", "1").returncode == 1 and not c.read("eval") and "Already cleaning" in c.read("osd")


def refused():
    c = Case()
    (c.t / "refuse").touch()
    r = c.run("keyboard", "5")
    return r.returncode == 1 and c.names("true") == [KEYBOARDS] and "Could not turn it off" in c.read("osd")


def countdown():
    c = Case()
    c.run("keyboard", "3")
    shown = [json.loads(l) for l in c.read("countdown").splitlines()]
    left = [int(s["value"]) for s in shown]
    return left[0] == 3 and left == sorted(left, reverse=True) and all(s["max"] == "3" for s in shown) \
        and shown[0]["progressText"] == "0:03"


def bad(*args):
    c = Case()
    return c.run(*args).returncode == 1 and not c.read("eval") and not c.read("timer")


def menu_file(before, folder="bin"):
    c = Case(folder=folder)
    path = c.home / ".config/omarchy/extensions/omarchy-menu.jsonc"
    if before is not None:
        path.parent.mkdir(parents=True)
        path.write_text(before)
    return c, path


def parse(text):
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    return json.loads(re.sub(r",(\s*})", r"\1", text))


OWN = '{\n  // my own notes\n  "personal": {"label":"Personal"},\n}\n'


def menu_add_remove(before):
    c, path = menu_file(before)
    ok = c.run("add", script="menu").returncode == 0
    first = path.read_text()
    ok &= parse(first)["trigger.cleaning"]["label"] == "Cleaning Mode"
    ok &= c.run("add", script="menu").returncode == 0 and path.read_text() == first
    ok &= c.run("remove", script="menu").returncode == 0
    return ok and path.read_text() == (before or "{\n}\n")


def menu_odd_file():
    c, path = menu_file('{ "a": {"label":"A"} }\n')
    r = c.run("add", script="menu")
    return r.returncode == 1 and path.read_text() == '{ "a": {"label":"A"} }\n' and "Add this line" in r.stderr


def menu_link():
    """A menu file kept elsewhere, such as in a dotfiles folder, stays a link."""
    c, path = menu_file(None)
    real = c.t / "dotfiles.jsonc"
    real.write_text(OWN)
    path.parent.mkdir(parents=True)
    path.symlink_to(real)
    c.run("add", script="menu")
    return path.is_symlink() and "trigger.cleaning" in real.read_text()


def menu_path(folder):
    """The menu entry must start the script from a folder with this name."""
    c, path = menu_file(None, folder)
    c.run("add", script="menu")
    action = parse(path.read_text())["trigger.cleaning"]["action"]
    r = subprocess.run(["bash", "-c", action + " keyboard 0"], env=c.env, capture_output=True, text=True)
    return "seconds must be" in r.stderr


def menu_remove_without_file():
    c, path = menu_file(None)
    return c.run("remove", script="menu").returncode == 0 and not path.exists()


CASES = {
    "keyboard only": lambda: switches("keyboard", KEYBOARDS),
    "touchpad only, with its second half": lambda: switches("touchpad", PAD),
    "touchscreen only": lambda: switches("touchscreen", SCREEN),
    "everything": lambda: switches("everything", KEYBOARDS + PAD + SCREEN),
    "capital letters are accepted": lambda: switches("Everything", KEYBOARDS + PAD + SCREEN),
    "everything on a desktop": lambda: switches("everything", ["kb-one"], DESKTOP),
    "touchpad that shares its name with pointing sticks": lambda: switches("touchpad", STICKS, ELITEBOOK, udev=ELITEBOOK_UDEV),
    "everything, with sticks of the same name once each": lambda: switches("everything", ["kb-one"] + STICKS, ELITEBOOK, udev=ELITEBOOK_UDEV),
    "touchpad only leaves a separate pointing stick on": lambda: switches("touchpad", ["synps/2-synaptics-touchpad"], THINKPAD, udev=THINKPAD_UDEV),
    "everything, with a separate pointing stick": lambda: switches(
        "everything", ["kb-one", "synps/2-synaptics-touchpad", "tpps/2-elan-trackpoint"], THINKPAD, udev=THINKPAD_UDEV),
    "a touchpad that was off stays off beside a pointing stick": lambda: switches(
        "everything", ["kb-one"] + STICKS[1:], ELITEBOOK, off={"touchpad": STICKS[0]}, udev=ELITEBOOK_UDEV),
    "a touchpad that was off stays off": lambda: switches("everything", KEYBOARDS + SCREEN, off=["touchpad"]),
    "a touchscreen that was off stays off": lambda: switches("everything", KEYBOARDS + PAD, off=["touchscreen"]),
    "says so if there is nothing to turn off": nothing_to_do,
    "menu offers all four on this laptop": lambda: offered(LAPTOP, ["Everything", "Keyboard", "Touchpad", "Touchscreen"]),
    "menu offers no touch devices on a desktop": lambda: offered(DESKTOP, ["Everything", "Keyboard"]),
    "30 seconds": lambda: chosen_time("30 seconds", 30),
    "1 minute": lambda: chosen_time("1 minute", 60),
    "2 minutes": lambda: chosen_time("2 minutes", 120),
    "5 minutes": lambda: chosen_time("5 minutes", 300),
    "Escape in the first menu": lambda: cancelled([""]),
    "Escape in the second menu": lambda: cancelled(["Keyboard", ""]),
    "nothing is turned off without the safety timer": busy,
    "turns back on if turning off fails": refused,
    "countdown": countdown,
    "refuses 0 seconds": lambda: bad("keyboard", "0"),
    "refuses 1000 seconds": lambda: bad("keyboard", "1000"),
    "refuses 5x": lambda: bad("keyboard", "5x"),
    "refuses -5": lambda: bad("keyboard", "-5"),
    "refuses an unknown device": lambda: bad("mouse", "5"),
    "menu entry, no file yet": lambda: menu_add_remove(None),
    "menu entry, file with own entries": lambda: menu_add_remove(OWN),
    "menu entry, unusual file is left alone": menu_odd_file,
    "menu entry, linked file": menu_link,
    "menu entry, folder with a space": lambda: menu_path("my bin"),
    "menu entry, folder with an apostrophe": lambda: menu_path("alex's bin"),
    "menu entry, folder with &": lambda: menu_path("a&b"),
    "menu remove without a file": menu_remove_without_file,
}


def attempt(item):
    try:
        return item[0], bool(item[1]()), ""
    except Exception as error:
        return item[0], False, repr(error)


with ThreadPoolExecutor(8) as pool:
    results = list(pool.map(attempt, CASES.items()))
for label, ok, error in results:
    print("ok  " if ok else "FAIL", label, error)
raise SystemExit(not all(ok for _, ok, _ in results))
