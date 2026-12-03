# Human Browser

<p align="center"><img src="human_browser/assets/icon.svg" alt="Shinobi" width="96"></p>

A local browser MCP with your own typing, mouse and scrolling pace.

The idea is simple: download it, run setup, connect your AI. You get a separate Chrome profile, sign in to the sites you need, and describe what you want done. Your everyday browser stays separate.

There’s a dark setup screen for the whole thing: **system check → your pace → your accounts → connect your AI**. No need to install Python or uv yourself.

[Preview the interface](design/shinobi-final.mockup.html) · [Shinobi icon](brand/shinobi.svg) · [Security and privacy](SECURITY.md)

## Get started

You need **Google Chrome**, an internet connection for the first install, and an **AI app that supports local MCP servers over stdio**.

1. On GitHub, choose **Code → Download ZIP**. Extract the **whole archive** into a permanent folder in your user account. Cloning the repository works too.
2. On **Windows x64 / ARM64**, double-click **Start-Windows.bat**. On **macOS with Apple Silicon**, open **Start-Mac.command**. Run from the extracted folder, using your normal account.
3. The first run opens a small installer window. It downloads the tools and dependencies into the project folder, then opens the dark setup screen in your browser. Later runs reuse the installed environment.
4. Run the system checks. If Chrome is missing, setup gives you a download link and a field for its location.
5. Set your pace if you want: type a few practice sentences, move your mouse and scroll in the test area. Stop recording and save. You can skip this step and use the defaults.
6. Click **Open my browser** and sign in to the sites you need, by hand, in the separate Chrome profile.
7. Copy the settings from the last step into your AI app’s local MCP settings. **Add** the `human-browser-community` entry while keeping your existing connections. Restart the connection or the app.

Then ask your AI: “Use human-browser-community to open the site and find the section I need.” Your AI app starts the MCP server when needed. You can close setup and the installer window.

Keep the project folder in place after connecting. If you move it, open setup and copy fresh settings. A web chat that cannot start local MCP servers cannot connect to this server. Setup leaves your other apps’ settings for you to edit.

## What gets installed

Everything used by the installer lives in the project folder:

- `.tools/` holds the local uv tool, Python runtime and cache.
- `.venv/` holds the project’s Python environment.

Your system Python, PATH, shell settings and global packages stay as they are. You can remove `.tools/cache` after installation to free up space.

The launchers download **uv 0.13.10** from its official GitHub Releases and verify its SHA-256 against `tools/uv-checksums.txt` before running it. uv installs **CPython 3.12.13** and the dependencies pinned in `uv.lock`. Downloads use GitHub and Python package servers. The first install needs internet; later runs may need it when the source or lock file changes.

On Windows, the launcher runs the built-in PowerShell with `-ExecutionPolicy Bypass` **for that process only** to execute the local setup script. The global policy stays unchanged. An organization may block scripts through its own policies. Check the source before allowing a downloaded script to run; the launcher does not require turning off OS protections.

On Mac, the downloaded launcher may need permission to run. If Finder reports a permissions error, inspect the source and run `bash Start-Mac.command` from a terminal in the project folder. Installation stays local and needs no administrator password. Extract the ZIP before running either launcher.

## Platform status

- **macOS 13+ / Apple Silicon:** installation, setup and browser control tested locally with real Chrome.
- **Windows 10/11 x64 and Windows ARM64:** launchers, Chrome discovery and keyboard shortcuts are implemented. A real Windows machine still needs testing before calling the Windows release stable. The included workflow checks installation and unit tests on Windows x64 when run on GitHub.
- **macOS Intel:** the launcher recognizes it, but the pinned `cryptography` dependency may need a source build with Xcode Command Line Tools, Rust and OpenSSL. One-click setup on Intel is not claimed.
- **Linux:** manual Python-package installation is available. A graphical launcher is not included; browser use needs a graphical session and Chrome or Chromium.

This is a source distribution with local setup scripts. Signed Windows executables and notarized Mac binaries are separate release work.

## Your data

Each user gets their own data directory:

- macOS: `~/Library/Application Support/human-browser-community`
- Windows: `%LOCALAPPDATA%\human-browser-community`
- Linux: `$XDG_DATA_HOME/human-browser-community` or `~/.local/share/human-browser-community`

It holds the `chrome/` profile, an optional `config.yaml`, and numerical settings in `motor-profile.json`. Site logins stay in that local Chrome profile. Your everyday Chrome profile and the older `~/.chrome-human` profile are protected from reuse. Existing cookies, passwords and calibration are not imported.

Setup listens on a random **127.0.0.1** port. Its API needs a random session token; changes also need the matching request origin. The token stays out of HTTP paths and request logs. The **Close setup** button stops the server. Without an active tab, it stops after five minutes. Chrome’s direct CDP port is a separate local interface available to local processes; the setup token does not protect that port.

Calibration in the new setup screen records only inside the practice area while you explicitly record. It sends and saves **numerical** typing intervals, scroll samples and an estimate of mouse pace. Text and key names stay in the tab’s memory until you reload or close it. There is no system-wide key capture, background screen recording or calibration collection server.

The optional `calibrate` command opens an advanced input lab. Its separate **Download JSON** button exports a full recording, including text. Keep those exports private.

**Your chosen AI app receives page content and screenshots.** If it uses a cloud model, that content may go to the model provider. Sign in only to the accounts you need and review important actions. Personal calibration does not guarantee passing bot checks. See [SECURITY.md](SECURITY.md) for the full boundaries.

## Developer commands

After setup, use `.venv/bin/python` on Mac/Linux or `.venv\Scripts\python.exe` on Windows:

```sh
.venv/bin/python -m human_browser gui
.venv/bin/python -m human_browser doctor
.venv/bin/python -m human_browser mcp-config
.venv/bin/python -m human_browser open
.venv/bin/python -m human_browser stop
```

`stop` closes the dedicated Chrome instance and keeps its logins. To remove your data, close that instance first, then delete only the data directory shown by `doctor`.

Set `HUMAN_BROWSER_HOME` to use a completely separate instance. `HUMAN_BROWSER_CONFIG` selects a different YAML file; see [config.example.yaml](config.example.yaml). If you use those variables during setup, add them to the MCP connection’s `env` too.

With Python and uv already installed:

```sh
uv sync --locked --extra dev
uv run --locked pytest -m "not integration"
uv run --locked pytest -m integration
```

Integration tests launch real Chrome with temporary profiles and use no personal accounts. The Cyrillic fixtures exercise multilingual input. If your AI app supports tool timeouts, allow 300 seconds for long text typed one character at a time.

Build a clean source archive with `python tools/package_source.py`. It includes only explicitly listed source files, leaving out environments, caches, profiles, personal settings and recordings. `.github/workflows/checks.yml` checks source installation and tests on Mac and Windows; it publishes nothing.

For an optional standalone Mac app, run `uv sync --locked --extra desktop-build`, then `uv run --locked python tools/build_macos.py`. Use a portable Python runtime compatible with the target macOS; the builder checks external dependencies and minimum OS versions. ZIP is the default, with an optional `--dmg`. A public binary release without Gatekeeper warnings requires your own Developer ID and Apple notarization.

Code license: [MIT](LICENSE). Dependencies and Google Chrome have their own licenses.
