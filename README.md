# ADB Transfer Deck

**Browse and transfer files between Windows and an Android device over USB — through `adb`, never MTP.**

[中文说明](README.zh-CN.md) · [Download](https://github.com/krait590/adb-transfer-deck/releases/latest) · [Report an issue](https://github.com/krait590/adb-transfer-deck/issues)

![screenshot](docs/screenshot.png)

MTP is why your file transfer freezes at 60%. Copying a few dozen gigabytes through Windows Explorer ends with a hung Explorer window, a device that "disconnected", and a half-written file. The driver didn't crash — the MTP session did.

This tool skips MTP entirely. It talks to the device through `adb`, which is a plain request/response channel over USB with none of MTP's per-file metadata transactions. It also adds the things Explorer can't do: multi-select, whole-folder transfers, a real queue, and live throughput.

## Features

- **File browser** — sidebar with quick locations, breadcrumbs, back/forward, sort by name/size/date, filter the current folder
- **Multi-select** — checkboxes, `Shift`-click for ranges, select-all, `Ctrl+A`, `Esc` to clear
- **Batch download** — pick files *and folders*; folders keep their directory structure
- **Batch upload** — files or an entire folder (structure preserved), or just drag files onto the window
- **Transfer queue** — per-job progress, live speed, ETA, a throughput sparkline, and per-job cancel
- **Never touches your disk on upload** — the browser stream is piped straight into the device
- **Single-file executable** — no Python, no Android SDK, no installer

![transfer queue](docs/transfer.png)

## Requirements

- Windows 10 or 11
- A USB cable that actually carries data, and USB debugging enabled on the device
- Edge or Chrome installed (used only as the window; no browsing happens)

## Install

1. Download `ADB-Transfer-Deck.exe` from [Releases](https://github.com/krait590/adb-transfer-deck/releases/latest)
2. On the device: **Settings → Developer options → USB debugging**
3. Run the exe and approve the "Allow USB debugging?" prompt on the device

`adb` is bundled, so nothing else needs installing.

## Using it

The interface is in Chinese. Button names below are quoted as they appear.

| Action | How |
|---|---|
| Open a folder | Click its name, or double-click the row |
| Download | Check the boxes, then **下载所选** ("download selected") — or double-click a file |
| Download a folder | Check the folder; the tree is recreated under the destination |
| Upload | **上传** ("upload") → files or folder, or drag files onto the window |
| Change save location | Click the path at the bottom of the sidebar |

Files land in a `下载` folder next to the executable by default — change it any time from the sidebar.

## Build from source

Requires Python 3.9+ and [platform-tools](https://dl.google.com/android/repository/platform-tools-latest-windows.zip) (`adb`).

```bat
pip install flask
build.bat
```

`build.bat` locates `platform-tools` (via `ANDROID_HOME`, `ANDROID_SDK_ROOT`, the default SDK path, or `PATH`), bundles `adb.exe` plus its two DLLs, and produces `dist\ADB-Transfer-Deck.exe`.

To run from source without packaging:

```bat
启动(源码).bat
```

If `adb` isn't in `PATH` and isn't bundled, set `ADB_PATH` to its full path, or point the app at it from **Settings**.

## How it works

A small Flask app on `127.0.0.1:8765` serves the UI and shells out to `adb`.

| Operation | Under the hood |
|---|---|
| List directory | `adb shell ls -la` (trailing slash matters — `/sdcard` is a symlink) |
| Download | `adb pull` to a `.part` file, progress polled from its size, then renamed |
| Upload | request body streamed into `adb exec-in "cat > path"` — binary-safe, no temp file |
| Folder transfer | tree walked with `find … -exec stat`, one job tracks aggregate progress |

Downloads use `adb pull` rather than `exec-out cat` because it measured ~93 MB/s against ~24 MB/s on the same hardware.

## Known limitations

- Windows only (uses the Win32 folder picker and an Edge/Chrome app window)
- No resume: an interrupted transfer restarts the file
- No rename/move yet
- One device at a time
- The window is Edge/Chrome in app mode, so the taskbar shows the browser's icon

## Credits

`adb` and the bundled DLLs come from Google's [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) and are redistributed under Google's terms, not this project's license.

## License

[MIT](LICENSE)
