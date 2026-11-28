# ADB 传输台

**用 USB 数据线在 Windows 和安卓设备之间传文件——全程走 `adb`，不经过 MTP。**

[English](README.md) · [下载](https://github.com/krait590/adb-transfer-deck/releases/latest) · [反馈问题](https://github.com/krait590/adb-transfer-deck/issues)

![界面](docs/screenshot.png)

用资源管理器走 MTP 传几十 GB，传到一半窗口卡死、设备"掉线"、文件只写了一半——这不是驱动坏了，是 MTP 会话自己断了。MTP 是按文件逐个协商的事务协议，每个文件都要平板端的媒体服务应答一次，大文件连续传输时最容易假死。

这个工具绕开 MTP，直接通过 `adb` 和设备的底层通道通信，同时补上资源管理器做不到的事：多选、整个文件夹、真正的传输队列、实时速度。

## 功能

- **文件浏览**：左侧导航（内部存储/下载/相册/图片/影片/音乐/文档）、面包屑、前进后退、按名称/大小/时间排序、当前目录关键词筛选
- **多选**：复选框勾选，`Shift` 点选连续范围，表头全选，`Ctrl+A` 全选，`Esc` 取消
- **批量下载**：文件和文件夹都能勾，文件夹下载会保留原有目录结构
- **批量上传**：选文件或整个文件夹（保留结构），也可以直接把文件拖进窗口
- **传输队列**：每个任务的进度、实时速度、剩余时间、速度曲线，可单独取消
- **上传不落地**：浏览器上传流直接灌进设备，不在本机留临时文件
- **单文件 exe**：自带上 adb，不用装 Python，不用装 Android SDK

![传输队列](docs/transfer.png)

## 使用

1. 平板插上数据线，打开 **设置 → 开发者选项 → USB 调试**
2. 平板弹出"允许 USB 调试吗" → 点**允许**（可勾选"一律允许"）
3. 双击 `ADB-Transfer-Deck.exe`

窗口打开后：左侧是常用位置，中间是平板文件列表，底部是传输队列。

程序会自己管好后台：窗口关掉后约 90 秒自动退出；如果还有传输任务在跑，会等任务完成再退。

| 操作 | 怎么做 |
|---|---|
| 进入文件夹 | 点文件夹名，或双击那一行 |
| 下载 | 勾选后点「下载所选」，或直接双击文件 |
| 下载整个文件夹 | 勾选文件夹即可，会按原结构还原 |
| 上传 | 点「上传」选文件或文件夹，也可以把文件拖进窗口 |
| 改保存位置 | 点左下角那行路径 |

文件默认存在程序旁边的 `下载` 文件夹，不占 C 盘。

## 速度参考

| 环节 | 实测 |
|---|---|
| 上传到设备 | 约 96 MB/s |
| 从设备下载 | 约 93 MB/s |

达不到的话，八成是线或接口的问题：充电线、太长的线、插在机箱前面板或 USB Hub 上，都会掉到 USB 2.0 的 30MB/s 上限。

## 从源码构建

需要 Python 3.9+ 和 [platform-tools](https://dl.google.com/android/repository/platform-tools-latest-windows.zip)（里面的 `adb`）。

```bat
pip install flask
build.bat
```

`build.bat` 会自动在 `ANDROID_HOME`、`ANDROID_SDK_ROOT`、默认 SDK 目录和 `PATH` 里找 `platform-tools`，把 `adb.exe` 和两个 DLL 一起打进 `dist\ADB-Transfer-Deck.exe`。

只想改界面不想打包，用 `启动(源码).bat`，改完刷新窗口即可。如果 `adb` 既不在 `PATH` 里也没被打包，设置环境变量 `ADB_PATH` 指向它，或在设置里手动指定。

## 实现要点

本地跑一个 Flask 服务（`127.0.0.1:8765`），界面是单页 HTML，后端把操作翻译成 `adb` 命令。

| 操作 | 实际做的事 |
|---|---|
| 列目录 | `adb shell ls -la`（必须带尾斜杠，`/sdcard` 是软链） |
| 下载 | `adb pull` 到 `.part` 文件，轮询大小算进度，完成后改名 |
| 上传 | 请求体直接灌进 `adb exec-in "cat > 路径"`，二进制安全且不落盘 |
| 文件夹传输 | `find … -exec stat` 遍历，单任务汇总进度 |

下载用 `adb pull` 而不是 `exec-out cat`，同一台设备实测前者约 93 MB/s、后者只有 24 MB/s。

## 已知限制

- 仅 Windows（用了 Win32 文件夹选择框和 Edge/Chrome 的应用窗口模式）
- 不支持断点续传，中断后需重传当前文件
- 暂无重命名/移动
- 一次只连一台设备
- 窗口本质是 Edge/Chrome 的应用模式，任务栏显示的是浏览器图标

## 说明

`adb` 及随附的两个 DLL 来自 Google 的 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)，按 Google 的条款分发，不适用本项目的许可证。

## 许可证

[MIT](LICENSE)
