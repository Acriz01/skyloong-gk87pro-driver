# Bringing the original effects over to this driver

[繁體中文](原廠燈效匯入教學.md) | [简体中文](import-effects.zh-CN.md) | **English**

The original lighting effects belong to the manufacturer, so they are not included in this program.
If the official GK6+ driver is on your computer, you can import them from your own copy. About 89 of them work on the GK87 Pro (based on GK6+ 8.0.3).

The import only reads the official driver's files. It doesn't change them, and it doesn't touch your keys or macros.

## Option 1: automatic import (recommended)

1. **Get the official driver ready.** If you don't have it, download GK6+ from the SKYLOONG website and install it.
   Open it once, connect the keyboard, then exit it completely: right-click its system tray icon → Exit.
2. **Open this program**, go to **Backup & Import** and press **Import original effects only**.
3. **When it tells you how many effects were imported, you are done.**
   If none were found, you are asked to choose a file; see "Choosing app.asar" below.
4. **Use the effects:** on the **Lighting** page they are at the top of the list under "My imported effects". Choose one and press **Write to keyboard**.

### Choosing app.asar

The original effects are packed into one file in the official driver's install folder:

```
<GK6+ install folder>\resources\app.asar
```

Not sure where that is? Right-click the GK6+ shortcut on your desktop → "Open file location", then open the `resources` folder.

## Option 2: import single files

If you only want a few effects, or someone shared an effect file with you:

1. Choose an effect in the official driver and use its export function to save it as an `.le` file.
2. In this program, open **Backup & Import** and press **Import effect files (.le)…**. You can choose several at once.

## Problems

| Problem | What to do |
|---|---|
| app.asar is empty or incomplete | That copy of the official driver is broken; run its installer again |
| No original effects were found | Make sure you chose the `app.asar` of GK6+, not of another program |
| Some effects couldn't be read | They are skipped; the others work normally |
| Fewer effects than in the official driver | Effects made for other models are skipped because their light positions don't match the GK87 Pro |
| The lights don't change after writing | Press Fn+- a few times to cycle the effect modes, or Fn+9 to turn on the backlight |

Imported effects are stored in `使用者資料\自訂燈效` (your user data folder) and are your own files.
Before sharing the program with others, delete the `使用者資料` folder so the original effects aren't passed on.
