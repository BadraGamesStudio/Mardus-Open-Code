# Mardus Open Code

![Mardus Open Code](website/assets/social-preview.png)

Open-source Windows AI coding assistant with chat, Python tools, a terminal, file tools, and a built-in browser.

مساعد ذكاء اصطناعي مفتوح المصدر لنظام Windows، للدردشة والبرمجة وتشغيل Python واستخدام الطرفية والملفات.

## التشغيل / Run

From the repository folder, run:

```powershell
python mardus_code_app.py
```

The app opens in your default browser. Python 3.9+ is required. Use `--server-only --port 8787` to start the local server without opening a browser.

## الشعار والصور / Logo and images

- The Mardus logo shown in the app header and welcome screen is `app/assets/favicon.png` (the same image is also used for the desktop window icon). Replace that file to use a different startup logo.
- To send a photo to the assistant, click the attachment button in the welcome screen or chat composer and choose an image.

## المميزات / Features

| Feature | Description |
|---|---|
| **UI** | DeepSeek-Harness-inspired look: DeepSeek blue palette, 280px sidebar, centered transcript, 28px composer, hairline borders, light/dark themes. |
| **Chat + API** | Streaming answers from Groq (OpenAI-compatible endpoint). Model/key can be changed in `app/config.js` or locally in `settings.json`. |
| **Login** | Email OTP (EmailJS) + guest mode, saved locally. SMTP fallback via `%LOCALAPPDATA%\MardusCode\settings.json`. |
| **Terminal** | PowerShell / CMD / Bash / WSL sessions with history, live output and project working directory. |
| **Python** | Code editor + runner with configurable timeout; `Ctrl+Enter` to run. |
| **Files** | Browse drives, preview, upload/download, open, reveal, delete to Recycle Bin. |
| **Screen** | Screenshot + Windows OCR + mouse/keyboard/window control. |
| **Agent** | Plans and executes real tasks with shell, Python, files, web search/fetch, downloads, screen control and verification. |
| **Browser** | Search and preview pages in-app; opens a local Chromium executable when available, then falls back to the system browser. |
| **Harness** | New `Harness` tab: DeepSeek-Harness-style typed tool registry, JSON-RPC 2.0 console, policy (allow/ask), events and cancellation. |
| **EXE** | `MardusCode.exe` + its files in one portable folder. |

---

Options:

```powershell
python mardus_code_app.py --server-only --port 8787
python mardus_code_app.py --no-browser
```

Set `MARDUS_CODE_CHROME` to override the Chromium executable path if needed.

---

## البناء / Build EXE

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

Output: **`MardusCode.exe`** in this folder (also a copy in `dist/`).
The executable bundles the UI; keep the app files beside it. If Chromium is not bundled, the app uses your system browser.

> Python 3.9+ is needed only to run from source or rebuild the EXE. The built app does not require Python, Node, Chrome or Edge on the target machine.

---

## المتصفح المدمج / Built-in browser

- Open the workbench (`Ctrl + \``) and click **Browser**.
- Type a search term → results come from the local engine (Bing/DuckDuckGo fallback).
- Type a URL (`https://...` or `example.com`) → the page is fetched locally and shown in the panel.
- **Open in Chromium** uses the local Chromium executable when available, otherwise your system browser.
- The agent's `open_url` tool follows the same fallback.

---

## Harness / بروتوكول الأدوات

ملفات من `deepseek-harness-master` مخزّنة في `harness-reference/` (مخطط الأدوات، بروتوكول SDK، أمان الجلب، Typed terminal). تم نقل أفكارها إلى Python في `harness_protocol.py` وتعمل داخل المحرك:

- `GET /api/harness/tools` — قائمة الأدوات مع `input_schema` وسياسة `allow / ask / deny`.
- `POST /api/harness/rpc` — أوامر `initialize`, `tools/list`, `tools/call`, `cancel`, `events/list`.
- الأدوات التي تغيّر النظام تحتاج `confirmed: true`؛ إخراج الويب موسوم كـ **UNTRUSTED** ولا يُنفَّذ كأوامر.
- بيانات الـ API تُحفظ محليًا في `%LOCALAPPDATA%\MardusCode\settings.json` ولا تُرسل إلى صفحة الواجهة؛ المحرك وحده يتصل بالمزوّد (`allowed_hosts` يحدّد الوجهات المسموحة).

---

## هيكل المجلد / Layout

```
MardusCode/
├─ MardusCode.exe          # built app (after running build_exe.ps1)
├─ mardus_code_app.py      # local server + desktop launcher + tools API
├─ harness_protocol.py     # ported Harness tool specs + JSON-RPC dispatcher
├─ harness-reference/      # source docs/schemas from deepseek-harness-master
├─ app/                    # UI: HTML, CSS, chat/auth JS, workbench JS, config
├─ build_exe.ps1 / .bat    # PyInstaller build
├─ version_info.txt        # EXE metadata
└─ README.md
```

---

## ملاحظات / Notes

- The local server listens on `127.0.0.1` only and every API call requires a random token injected into the page.
- Agent actions run automatically by default; enable **Ask before each action** in the agent banner for confirmation prompts.
- Logs: `%LOCALAPPDATA%\MardusCode\logs\app.log`.
- Windows SmartScreen may warn because the EXE is not digitally signed → *More info → Run anyway*.
- If Chromium fails to start, check `MARDUS_CODE_CHROME` and the log file.
