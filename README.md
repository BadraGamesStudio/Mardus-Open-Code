# Mardus Open Code

![Mardus Open Code](website/assets/social-preview.png)

Open-source Windows AI workspace for chat, Python, terminal, file management, screen control, agent tools, and web browsing.

## Features

- Streaming AI chat with configurable providers and models
- Python editor and runner
- Terminal sessions with live output
- File browsing, previews, and uploads
- Screen capture, OCR, and desktop controls
- Agent tools for files, web, Python, and terminal tasks
- Built-in web search and page preview
- Light and dark themes
- Optional email OTP login and guest mode

## Getting started

Requirements: Python 3.9 or newer.

Run from the repository folder:

```powershell
python mardus_code_app.py
```

The app opens in your default browser. To run the local server without opening a browser:

```powershell
python mardus_code_app.py --server-only --port 8787
```

Use `--no-browser` to start the server without opening a page.

## API configuration

Configure a provider in the app settings or in `app/config.js`. API keys saved through the app are stored locally and are not included in this repository.

## Branding and images

![Badra Games Studio](website/assets/badra-games-studio.jpg)

![Mardus logo](app/assets/mardrus-logo.jpg)

The app header and welcome screen use `app/assets/favicon.png`. Replace that file to change the startup logo. To send an image to the assistant, use the attachment button in the welcome screen or chat composer and choose an image file.

## Project links

- [Mardus Code on itch.io](https://yn-dev.itch.io/mardus-code)
- [Mardus Code website](https://marduscode.netlify.app)
- [Mardus AI website](https://mardusai.netlify.app)
- [YNDev on YouTube](https://www.youtube.com/@YNDev6)
- [Badra Games Studio on YouTube](https://www.youtube.com/@BadraGamesStudio1)

## Build the Windows executable

Run:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

The build produces `MardusCode.exe`. Keep the app files beside the executable. When a local Chromium executable is unavailable, Mardus Code uses the system browser.

## License

Mardus Open Code is licensed under the MIT License. See `LICENSE`.
# Mardus Open Code

![Mardus Open Code](website/assets/social-preview.png)

Open-source Windows AI workspace for chat, Python, terminal, file management, screen control, agent tools, and web browsing.

## Features

- Streaming AI chat with configurable providers and models
- Python editor and runner
- Terminal sessions with live output
- File browsing, previews, and uploads
- Screen capture, OCR, and desktop controls
- Agent tools for files, web, Python, and terminal tasks
- Built-in web search and page preview
- Light and dark themes
- Optional email OTP login and guest mode
- Typed Harness tool registry and JSON-RPC interface

## Getting started

Requirements: Python 3.9 or newer.

Run from the repository folder:

```powershell
python mardus_code_app.py
```

The app opens in your default browser. To run the local server without opening a browser:

```powershell
python mardus_code_app.py --server-only --port 8787
```

Use `--no-browser` to start the server without opening a page.

## API configuration

Configure a provider in the app settings or in `app/config.js`. API keys saved through the app are stored locally and are not included in this repository.

## Branding and images

![Badra Games Studio](website/assets/badra-games-studio.jpg)

![Mardus logo](app/assets/mardrus-logo.jpg)

The app header and welcome screen use `app/assets/favicon.png`. Replace that file to change the startup logo. To send an image to the assistant, use the attachment button in the welcome screen or chat composer and choose an image file.

## Project links

- [Mardus Code on itch.io](https://yn-dev.itch.io/mardus-code)
- [Mardus Code website](https://marduscode.netlify.app)
- [Mardus AI website](https://mardusai.netlify.app)
- [YNDev on YouTube](https://www.youtube.com/@YNDev6)
- [Badra Games Studio on YouTube](https://www.youtube.com/@BadraGamesStudio1)

## Build the Windows executable

Run:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

The build produces `MardusCode.exe`. Keep the app files beside the executable. When a local Chromium executable is unavailable, Mardus Code uses the system browser.

## Harness reference materials

`harness-reference/` contains documentation and schemas from [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness). Its MIT license notice is preserved in that folder. See `THIRD_PARTY_NOTICES.md` for details.

## License

Mardus Open Code is licensed under the MIT License. See `LICENSE`.
