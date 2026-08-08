#!/usr/bin/env python3
"""
Patch script for x11_flutter-test.

Fixes: app crash/exit right after launching X11 mode.

Root cause: X11FlutterPlugin.kt calls com.termux.x11.CmdEntryPoint.main()
directly inside the MethodChannel "launchXServer" handler, which runs on
the Android UI/main thread. CmdEntryPoint.main() is a blocking X server
event loop that never returns while the server is running, so it hangs
the UI thread -> ANR / watchdog kill -> app force-closes right after
trying to enter termux-x11 mode. This happens regardless of which
Termux:X11 app version is installed on the device, because this plugin
does not use the external app at all -- it bundles its own copy of
termux-x11 (JitPack artifact 'com.github.tiny-computer:termux-x11') baked
directly into the APK at build time.

Fix: run CmdEntryPoint.main() on a background daemon thread instead of
the UI thread.

Usage:
    python3 patch_x11_flutter_thread_fix.py /path/to/x11_flutter-test
"""
import sys
import pathlib

TARGET_REL = "android/src/main/kotlin/com/example/x11_flutter/X11FlutterPlugin.kt"

OLD = """                    // 启动X服务器，使用传入的参数
                    com.termux.x11.CmdEntryPoint.main(xserverArgs.toTypedArray())
                    result.success(0)"""

NEW = """                    // 启动X服务器，使用传入的参数
                    // NOTE: CmdEntryPoint.main() is a blocking X server event loop that
                    // never returns while the server is alive. Calling it directly here
                    // blocks the UI/main thread (MethodChannel callbacks run on the
                    // platform thread), which triggers an ANR / watchdog kill and makes
                    // the app crash or exit right after launch. Run it on a background
                    // thread instead and return success immediately.
                    Thread {
                        try {
                            com.termux.x11.CmdEntryPoint.main(xserverArgs.toTypedArray())
                        } catch (e: Exception) {
                            android.util.Log.e("X11FlutterPlugin", "X server thread crashed: ${e.message}", e)
                        }
                    }.apply {
                        name = "termux-x11-cmd-entry"
                        isDaemon = true
                        start()
                    }
                    result.success(0)"""


def main():
    if len(sys.argv) != 2:
        print("Usage: python3 patch_x11_flutter_thread_fix.py /path/to/x11_flutter-test")
        sys.exit(1)

    repo_root = pathlib.Path(sys.argv[1]).resolve()
    target = repo_root / TARGET_REL

    if not target.exists():
        print(f"ERROR: file not found: {target}")
        sys.exit(1)

    content = target.read_text(encoding="utf-8")

    if NEW in content:
        print("Already patched, nothing to do.")
        sys.exit(0)

    if OLD not in content:
        print("ERROR: expected original code block not found. "
              "The file may have already been modified differently. "
              "Aborting to avoid corrupting it.")
        sys.exit(1)

    content = content.replace(OLD, NEW)
    target.write_text(content, encoding="utf-8")
    print(f"Patched: {target}")


if __name__ == "__main__":
    main()
