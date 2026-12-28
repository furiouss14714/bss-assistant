# BSS AI Companion

A Windows desktop companion for Bee Swarm Simulator. It can answer BSS questions without a screenshot, optionally keep a live view of the Roblox window, and give automatic AI coach suggestions while enabled. The companion does not control Roblox.

## Install

Download and run **BSS AI Companion Setup.exe** from a GitHub Release. The installer is per-user and does not need administrator access. Type an install folder or click **Browse…** to choose one. It creates Start Menu and optional desktop shortcuts, and adds an uninstall entry.

## AI setup

The app supports a local Ollama model or the OpenAI API. Select the provider in AI settings. Ollama needs a vision capable model such as `llava` for screenshots and AI coach. Text-only questions work without screen access. OpenAI mode requires an API key and may use account credits.

Screen access is opt-in. “Allow this session” lasts until the app closes; “Always allow” persists until screen access is stopped. The app captures the Roblox window every two seconds while access is on. Screenshots are sent to the selected AI only for a question or an enabled AI coach check (about every 25 seconds).

## Build on Windows

Install Python 3.12, then run:

```powershell
python -m pip install -r requirements.txt
.\package.ps1
```

The two executables are written to `dist\`.

## GitHub releases

The packaged app checks the latest GitHub Release when it starts. New installers download in the background; the companion applies the update to the selected install folder and relaunches. It verifies the installer's SHA-256 digest when GitHub provides one.

To publish a new version, update `version.txt`, commit, and push it to `main`. The included GitHub Actions workflow builds and publishes that version. Source changes alone do not publish a release.

