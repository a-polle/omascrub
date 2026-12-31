# Omascrub

Cleaning mode for Omarchy.

Turn off the keyboard, touchpad or touchscreen for a while, so you can wipe them without typing, clicking or opening things.

![The time menu and the countdown](preview.png)

1. Press **Super + Space** and type "clean", or click the broom in the bar.
2. Pick **Everything**, **Keyboard**, **Touchpad** or **Touchscreen**.
3. Pick 30 seconds, 1, 2 or 5 minutes.

A countdown shows the time left. At the end everything turns back on by itself.

## Install

```sh
omarchy plugin add https://github.com/a-polle/omascrub.git --enable
```

This puts the broom in the bar. To add it to the Omarchy menu as well:

```sh
~/.config/omarchy/plugins/a-polle.clean-mode/bin/menu add
```

That adds a "Cleaning Mode" entry to `~/.config/omarchy/extensions/omarchy-menu.jsonc` and keeps the previous version next to it as `omarchy-menu.jsonc.bak`.

Tested on Omarchy 4.6.1 with Hyprland 0.57 on one laptop. It needs nothing that Omarchy does not already include.

## Good to know

- **There is no early stop** when everything is off. With only one device off, the others keep working.
- **Your keyboard comes back even if something crashes.** Before anything is turned off, a separate systemd timer is set to turn it on again 3 seconds after the countdown. If Hyprland does not answer, it keeps trying for at least ten minutes.
- **Everything** also turns off pointing sticks, such as the red one on a ThinkPad. **Touchpad** leaves them on, except on laptops where the stick has the same name as the touchpad, as on the HP EliteBook 840 G8. They then turn off together.
- An external mouse stays on. External keyboards turn off with the built-in one, unless you connect them during the countdown.
- Holding the power button still forces the computer off. Some brightness and backlight keys are handled by the laptop itself and may still react.
- Wiping can switch Caps Lock or Num Lock. Press the key once afterwards if so.
- A touchpad or touchscreen that you had already switched off in Omarchy stays off.

## From a terminal

`bin/clean-mode keyboard 45` turns off the keyboard for 45 seconds. The devices are `keyboard`, `touchpad`, `touchscreen` and `everything`, the time is 1 to 999 seconds.

## Remove

```sh
~/.config/omarchy/plugins/a-polle.clean-mode/bin/menu remove
omarchy plugin remove a-polle.clean-mode
```

## Where things are

- `bin/clean-mode` does the work. It uses the same Hyprland switch as Omarchy's own touchpad toggle.
- `bin/menu` adds or removes the menu entry.
- `BarWidget.qml` is the broom in the bar.
- `tests/offline.py` tests the menus, the device choice and the times with stand-ins, so nothing is turned off.
- `tests/live.py` tests the script on a running desktop with virtual keyboards, so your real one keeps working. It needs python-evdev and access to `/dev/uinput`.

The plugin was first called Cleaning Mode, so its ID and folder are still `a-polle.clean-mode`.

MIT license.
