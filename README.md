# DarkChat

A desktop chat app for Windows that works with OpenAI-compatible APIs. Bring your own key (BYOK); everything runs on your PC.
The source code is open: all `.py` files are included, and there are no prebuilt `.exe` files.

> **Status: beta (v0.1.0).** I built this for myself and it hasn't been tested much yet.
> If something breaks, run `run-debug.bat` and attach the error text to an Issue.

## Installation
1. Unpack the archive into any folder.
2. Run `install.bat`. It installs Python 3.10+ and the required libraries (including `pystray` and `Pillow` for the tray and icon),
   optionally Node.js and voice recognition, and creates a desktop shortcut.
3. Open DarkChat, pick a provider (`/provider`), enter your key (`/key ...`), then try `/help`.

> **Important:** run `/provider` first, then `/key`. The key is saved for the **active** provider.
> `darkapi` (`darkapi.shop`) is selected by default, and there is also a ready-made `jaxis` profile.
> These are just presets and can be removed (`/provider del name`). If you have a key from OpenAI, DeepSeek, etc.,
> switch to the right provider before entering it.

## Features
- **Providers:** OpenAI, OpenRouter, DeepSeek, Anthropic, Gemini, Groq, Mistral, xAI, Ollama, LM Studio,
  and any custom endpoint (`/provider add`).
- **Response control:** `/stop` (the "Stop" button, Esc), `/retry`, `/edit` - stop, regenerate, and edit the last message.
- **Token usage:** `/usage` by day, provider, and conversation, plus a daily limit via `/usage limit 200k`.
- **Keys** in `config.json` are encrypted with Windows DPAPI (`/vault`).
- **Telegram:** control from your phone, voice messages, photos (sent to the model as images; requires a vision-capable model).
- **Tools** (MCP): files, browser, launching programs. On PC, put an image in `DarkChat-workspace`
  and ask the model to read the file.

## Appearance
- `/theme` - 21 built-in themes; interface colors and the icon change together. `/theme random` picks a random one.
- `/theme custom #ff8800` - a custom theme built from a single color (`light` for a light theme).
- `/theme icon name` - the icon in another theme's colors; `/theme shape circle|tile|squircle|flame` - the icon shape.
- **Tray:** an icon next to the clock. Left-click opens the window, right-click opens the menu. The tooltip shows the Telegram status.
  `/tray on` - the close button minimizes to the tray instead of quitting (to exit: `/exit` or the tray menu).

## What the app does with your network and PC
- Requests go to the provider you chose. Nowhere else, except for the items below.
- The Telegram remote is **off by default** (`/tg`). The bot responds only to the linked Telegram ID.
  `/key`, `/tg`, `/approve`, and changing the limit are available only in the app window.
- Tools (`/tools on`) are also **off by default**: files only in `DarkChat-workspace`,
  an automated browser, launching programs from the Start menu, and opening links.
  Anything that changes something requires your confirmation (`/approve`).
- Downloads during installation and first use: Python and Node.js (winget), pip and npm packages,
  and the Whisper model for voice messages.
- The app doesn't launch itself on Windows startup and doesn't take screenshots.

Data is stored in `%APPDATA%\DarkChat`: config, conversations, `usage.json`, and images from Telegram.
Encryption protects the file on disk, but not against a program running under your own user account.

If Windows or your browser complains about the `.bat` files from the archive, that's the usual protection for downloaded files;
you can read the code yourself.

## License
Code: [MIT](LICENSE). The icon and files in `assets/` are not covered by this license; the author retains the rights to them.
