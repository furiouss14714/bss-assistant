# BSS AI Companion

A Windows desktop sidekick for Bee Swarm Simulator. Ask BSS questions with or without a screenshot, opt in to a live Roblox window preview, and enable automatic AI coach suggestions. It does not control Roblox.

## Download

Get **BSS AI Companion Setup.exe** from the [latest GitHub Release](https://github.com/furiouss14714/bss-assistant/releases/latest). The per-user installer creates Start Menu and optional desktop shortcuts and does not need administrator access.

## Features

- Text-only BSS questions work without screen access.
- “Allow this session” and “Always allow” keep a live Roblox window preview; screen access can be stopped any time.
- The optional AI coach checks the current screen about every 25 seconds and posts a suggestion.
- Choose Midnight, Honey, Sky, or Light themes and customize a Bee, Firefly, or Bot buddy.
- The app does not click, move, or control Roblox.

## AI setup

Select Ollama (local) or OpenAI API in AI settings. Ollama needs a vision model such as `llava` for screen questions and AI coach; install it with `ollama pull llava`. Text-only questions do not need a vision model. OpenAI mode requires an API key and may use account credits.

Screenshots are captured locally every two seconds while screen access is on. They are sent to the selected AI only when you ask a screen question or enable AI coach.

## Build

Install Python 3.12 on Windows, then run:

```powershell
python -m pip install -r requirements.txt
.\package.ps1
```

The app and setup executables are written to `dist\`. GitHub Actions builds the Windows installer and publishes it to the `v1.0.0` Release when project files change on `main`.
