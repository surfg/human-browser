# GitHub copy

## Repository description

A local browser MCP with your own typing, mouse and scrolling pace. Download it, run setup, connect your AI.

## Project introduction

The idea is simple: let your AI use a separate browser, at your pace.

Download Human Browser, run the setup, and record how you type, move your mouse and scroll. Sign in to the sites you need, connect it to your AI app through MCP, and describe what you want done.

It runs on your computer. Your everyday browser stays separate. You can see what it does, and your accounts are the ones you choose to sign in to.

No need to install Python or uv by hand. The launcher handles the local environment, and the setup screen walks you through the rest.

It needs Google Chrome and an app that supports local MCP servers. Your AI app receives page content, so a cloud model may send that content to its provider.

Mac with Apple Silicon has been tested. Windows launchers are included, but testing on a real Windows machine is still pending.

## First release notes

Human Browser is ready to try from source.

- Dark setup screen with the Shinobi icon.
- Four steps: system check, your pace, your accounts, connect your AI.
- Mac and Windows launchers with local Python and dependency setup.
- A separate Chrome profile for your own accounts.
- Optional calibration that saves numerical timing and movement settings.
- Ready-to-copy MCP connection settings.

Download the source archive, extract it, and open `Start-Mac.command` or `Start-Windows.bat`. Follow setup, sign in, and connect your AI app.

Windows is still awaiting a real-machine check. Calibration does not guarantee passing bot checks. Read the README and security notes before using signed-in accounts.
