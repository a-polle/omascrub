#!/usr/bin/env python3
"""Check clean-mode against the running Hyprland with a virtual keyboard.

A small hyprctl wrapper hides every other keyboard from the script, so the real
one keeps working. A temporary binding on F24 shows whether Hyprland still acts
on its keys. Needs python-evdev and access to /dev/uinput.
"""
import json, os, pathlib, signal, subprocess, tempfile, time
from evdev import UInput, ecodes as e

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = str(HERE.parent / "bin/clean-mode")
RAW = 'Clean "mode" \\ test'
UNIT = "clean-mode-restore.timer"
REAL = subprocess.check_output(["which", "hyprctl"], text=True).strip()

keys = UInput({e.EV_KEY: list(range(1, 195))}, name=RAW, vendor=0x1234, product=0x5678)
time.sleep(1.5)


def device():
    devices = json.loads(subprocess.check_output([REAL, "devices", "-j"]))["keyboards"]
    return next(k for k in devices if k["name"].startswith("clean-") and "test" in k["name"])


NAME = device()["name"]


def works():
    """Does pressing F24 on the virtual keyboard trigger its binding?"""
    probe.unlink(missing_ok=True)
    for value in (1, 0):
        keys.write(e.EV_KEY, e.KEY_F24, value)
        keys.syn()
        time.sleep(0.05)
    time.sleep(0.4)
    return probe.exists()


def eval_lua(text):
    subprocess.run([REAL, "eval", text], check=True, stdout=subprocess.DEVNULL)


def timer_active():
    return subprocess.run(["systemctl", "--user", "-q", "is-active", UNIT]).returncode == 0


tmp = tempfile.TemporaryDirectory()
probe = pathlib.Path(tmp.name) / "probe"
wrapper = pathlib.Path(tmp.name) / "hyprctl"
wrapper.write_text(f"""#!/bin/bash
[[ -e {tmp.name}/broken && $1 == eval ]] && exit 7
[[ -e {tmp.name}/hung && $1 == eval ]] && exec sleep 60
if [[ $1 == devices ]]; then
  {REAL} devices -j | jq '.keyboards |= map(select(.name | startswith("clean-")))'
else
  exec {REAL} "$@"
fi
""")
wrapper.chmod(0o755)
env = dict(os.environ, PATH=f"{tmp.name}:{os.environ['PATH']}")


def start(seconds):
    return subprocess.Popen([SCRIPT, "keyboard", str(seconds)], env=env)


failed = 0


def check(label, ok):
    global failed
    failed += not ok
    print("ok  " if ok else "FAIL", label, flush=True)


try:
    eval_lua(f'hl.bind("code:202", hl.dsp.exec_cmd("touch {probe}"))')
    lua_name = NAME.replace("\\", "\\\\").replace('"', '\\"')
    eval_lua(f'hl.device({{ name = "{lua_name}", kb_layout = "us" }})')
    time.sleep(0.3)
    layout = device()["layout"]
    check(f"keyboard works before (name {NAME!r}, layout {layout})", works() and layout == "us")

    run = start(5)
    time.sleep(2)
    check("keyboard is off while cleaning", not works())
    check("a second run is refused", start(5).wait() == 1)
    check("the refused run did not turn it back on", not works())
    eval_lua(f'hl.device({{ name = "{lua_name}", enabled = true }})')
    time.sleep(1.6)
    check("it is off again after something else turned it on", not works())
    check("the run ends normally", run.wait() == 0)
    check("keyboard works after", works())
    check("its own layout is kept", device()["layout"] == layout)
    check("the timer is gone", not timer_active())

    run = start(60)
    time.sleep(2)
    run.send_signal(signal.SIGTERM)
    run.wait()
    check("stopping the script turns it back on", works() and not timer_active())

    run = start(3)
    time.sleep(2)
    run.kill()
    run.wait()
    check("after a crash it is still off", not works())
    time.sleep(7)
    check("then systemd turns it back on", works() and not timer_active())

    run = start(2)
    time.sleep(1.2)
    (pathlib.Path(tmp.name) / "broken").touch()
    run.wait()
    check("if turning on fails, the timer is kept", timer_active())
    (pathlib.Path(tmp.name) / "broken").unlink()
    time.sleep(6)
    check("and it turns the keyboard back on", works())

    for fault in ("broken", "hung"):
        flag = pathlib.Path(tmp.name) / fault
        eval_lua(f'hl.device({{ name = "{lua_name}", enabled = false }})')
        flag.touch()
        restore = subprocess.Popen([SCRIPT, "--restore", NAME], env=env)
        time.sleep(4)
        check(f"restore keeps trying while Hyprland is {fault}", restore.poll() is None and not works())
        flag.unlink()
        check(f"and works once it is no longer {fault}", restore.wait(8) == 0 and works())

    for args in (["keyboard", "0"], ["keyboard", "5x"], ["mouse", "5"], ["keyboard", "1000"]):
        result = subprocess.run([SCRIPT, *args], env=env, stderr=subprocess.DEVNULL)
        check(f"refuses {args}", result.returncode == 1 and not timer_active())
finally:
    eval_lua('hl.unbind("code:202")')
    keys.close()
    tmp.cleanup()
raise SystemExit(failed > 0)
