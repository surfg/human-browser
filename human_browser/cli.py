"""Local setup commands; registration is printed, never applied automatically."""
from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys

from .config import load_config
from .paths import chrome_binary, state_dir
from .desktop import mcp_config, set_chrome, status


async def calibration_session() -> None:
    from .lab import serve
    task = asyncio.create_task(serve())
    loop = asyncio.get_running_loop()
    registered = False
    if sys.platform != 'win32':
        loop.add_signal_handler(signal.SIGTERM, task.cancel)
        registered = True
    try:
        await task
    except asyncio.CancelledError:
        pass
    finally:
        if registered:
            loop.remove_signal_handler(signal.SIGTERM)


async def open_browser(url: str) -> None:
    from .browser import HumanBrowser
    b = HumanBrowser(load_config(overrides={"chrome": {"background": False}}))
    b.validate_url(url)
    try:
        await b.new_tab(url)
        print("Chrome opened with a dedicated Human Browser profile.")
    finally:
        if b.session:
            await b.session.close()


async def stop_browser() -> None:
    from .browser import HumanBrowser
    from .cdp import CDPSession
    b = HumanBrowser(load_config())
    if not await b.is_up():
        print("No running Chrome found for this profile.")
        return
    version = await b._http("/json/version")
    s = CDPSession(version["webSocketDebuggerUrl"])
    await s.connect()
    try:
        await s.send("Browser.close")
    finally:
        await s.close()
    print("Dedicated Chrome closed. Profile retained for your next session.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Human Browser: local MCP and calibration")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="Start the MCP server over stdio")
    p = sub.add_parser("gui", help="Open the local setup window")
    p.add_argument('--no-browser', action='store_true', help='Serve without opening a tab')
    p.add_argument('--ready-file', help='Optional local status file for launchers')
    p = sub.add_parser("open", help="Open your dedicated Chrome for manual login")
    p.add_argument("url", nargs="?", default="about:blank")
    sub.add_parser("calibrate", help="Open the local input calibration page")
    sub.add_parser("doctor", help="Check configuration without opening Chrome")
    sub.add_parser("mcp-config", help="Print MCP client configuration without modifying it")
    sub.add_parser("desktop-status", help="Print onboarding status without opening Chrome")
    p = sub.add_parser("set-chrome", help="Save the Chrome executable selected by the owner")
    p.add_argument("path")
    sub.add_parser("stop", help="Close only this application's dedicated Chrome")
    args = parser.parse_args()
    try:
        if args.command == "serve":
            from .server import main as serve
            serve()
        elif args.command == "gui":
            from .gui import main as gui
            gui(no_browser=args.no_browser, ready_file=args.ready_file)
        elif args.command == "open":
            asyncio.run(open_browser(args.url))
        elif args.command == "calibrate":
            asyncio.run(calibration_session())
        elif args.command == "stop":
            asyncio.run(stop_browser())
        elif args.command == "doctor":
            cfg = load_config()
            print(json.dumps({"chrome": chrome_binary(cfg["chrome"].get("binary")),
                              "data_dir": str(state_dir()), "profile": cfg["chrome"]["profile_dir"],
                              "motor_profile": cfg.get("motor_profile"), "security": cfg["security"]},
                             ensure_ascii=False, indent=2))
        elif args.command == "mcp-config":
            print(json.dumps(mcp_config(), indent=2))
        elif args.command == "desktop-status":
            print(json.dumps(status(), ensure_ascii=False))
        elif args.command == "set-chrome":
            set_chrome(args.path)
            print("Chrome selected.")
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
