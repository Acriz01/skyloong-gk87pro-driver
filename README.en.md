# skyloong-gk87pro-driver

[繁體中文](README.md) | [简体中文](README.zh-CN.md) | **English**

An unofficial driver for the SKYLOONG GK87 Pro keyboard, made to replace the official GK6+ software.
Written from the ground up in Python, with public source code, a keyboard tester and a full manual. The interface is available in Traditional Chinese, Simplified Chinese and English.

Current version: **1.4.0** ([changelog, in Chinese](CHANGELOG.md))

![My GK87 Pro](docs/images/keyboard.jpg)

This is my own GK87 Pro, with two knobs and the screen module. The driver was written for it and has been used to write to it.

![Keys page](docs/images/keys.en.png)

## What it can do

- **Keys**: change any key, what it does with Fn held, and tap/hold on the split space bar
- **Knobs**: separate functions for turn left, turn right and press, plus ready-made sets
- **Macros**: record a series of keys, store it in the keyboard and play it with one key
- **Lighting**: the standard layer's effect list and effects triggered by a key; [import the original effects from the official driver](docs/import-effects.en.md)
- **Screen module**: sync the time, send images and GIFs (cropped and dimmed automatically), dark calendar card
- **Keyboard test**: check that every key responds and doesn't double-press; designed to cover Win, volume keys and knobs too
- **Backup**: automatic backup before every write; can import settings from the official driver

Settings are stored in the keyboard. Close the program when you are done; nothing keeps running in the background.

| Screen: calendar card | Keyboard test |
|---|---|
| ![Screen page](docs/images/screen.en.png) | ![Keyboard test page](docs/images/keytest.en.png) |

Program screenshots were taken with the built-in simulated keyboard.

## Getting started

You need Windows 10 or 11 and [Python 3.7 or newer](https://www.python.org/downloads/).
Tick "Add python.exe to PATH" when installing Python. An existing Anaconda installation works too.

1. On this page, press the green **Code** button → **Download ZIP**, then unzip it.
2. Double-click `Install USB packages (optional).bat` to install two recommended packages (only once).
3. Close the official GK6+ driver: right-click its system tray icon → Exit.
4. Connect the keyboard with its USB cable and set the side switch to wired mode.
5. Double-click `Start GK87Pro Driver.bat`. Change the language at the bottom left.

> **If you changed keys with the official driver before:** the keyboard can't send its settings back to the computer.
> Before your first write, open **Backup & Import** and press **Import from official driver**; otherwise your changes will be overwritten by the defaults.

No keyboard? Try `Simulation mode (no keyboard).bat`.

If the program doesn't start, run `Debug mode (shows errors).bat` to see the error message.

More documentation:

- Manual: the **Manual** page in the program, or download and open [docs/manual.en.html](docs/manual.en.html)
- [Importing the original effects](docs/import-effects.en.md)

## Supported keyboards

| Firmware ID | Status |
|---|---|
| `0x80222510` | Written to on a real keyboard |
| `0x90222510`, `0x90222511` | Data included, not yet tried on a real keyboard |

Your firmware ID is shown on the home page after connecting. Other models can only be viewed, not written to.

### Not yet confirmed on real hardware

These passed simulated tests but haven't been confirmed on real hardware:

- how the built-in effects look on the keyboard
- receiving Win, volume keys and knobs on the keyboard test page in Windows
- reconnecting and sending an image after the screen is erased
- connecting automatically at startup and after replugging
- canceling an image upload

## Safety

- What is written to the keyboard was compared byte by byte with the official GK6+ 8.0.3: 263 configurations, all identical.
- Only commands that the official driver and the official screen tool also send are used. Dangerous ones, such as flashing firmware, are blocked in the program.
- Keys received on the keyboard test page are only shown on screen and never saved.

## Changing the program

```
run_gk87pro.pyw    entry point
gk87tool/          the program (ui/ = windows, lang/ = translations)
resources/         key position numbers, default functions, built-in effects
開發者用/           automated tests and small tools (for developers)
```

Start with `gk87tool/__init__.py`, which describes the architecture. Code comments and the developer notes in `readme.txt` are in Traditional Chinese.
To improve a translation, edit `gk87tool/lang/en.json` (original text on the left, translation on the right).

Run the tests after making changes. They only use a simulated keyboard and screen:

```
python 開發者用/run_tests.py
```

## License

[MIT License](LICENSE).

No program code files, effect files or firmware from the manufacturer are included; the built-in effects were made for this project.
For compatibility with the keyboard, the communication format, key position numbers and default key functions follow the official driver, which was studied for this purpose.

This is an unofficial personal project, not affiliated with SKYLOONG. Use it at your own risk.
SKYLOONG and GK87 Pro are the manufacturer's names and are used here only to say which keyboard is supported.
