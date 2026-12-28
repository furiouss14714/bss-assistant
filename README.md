# BSS AI Companion

A Windows desktop companion for Bee Swarm Simulator. It can answer BSS questions without a screenshot, optionally keep a live view of the Roblox window, and give automatic AI coach suggestions while enabled. The companion does not control Roblox.

## Install

Download and run **BSS AI Companion Setup.exe** from a GitHub Release. The installer is per-user and does not need administrator access. Type an install folder or click **Browse…** to choose one. It creates Start Menu and optional desktop shortcuts, and adds an uninstall entry.

## AI setup

The app supports a local Ollama model, OpenAI API, or Gemini API. For Gemini, create a key at [Google AI Studio](https://aistudio.google.com/apikey), choose **Gemini API** in AI settings, and paste the key into **Gemini API key**. The default model is `gemini-3.5-flash-lite`, Google's fast, cost-efficient multimodal model that supports images. For the best screenshot understanding, choose Gemini and allow screen access. Local Ollama does not need an API key; run `ollama pull llava:7b`, then use `http://localhost:11434` and model `llava:7b`. OpenAI mode requires an API key. Chat questions automatically search the web for current BSS information and pass relevant results to the selected model. Search uses DuckDuckGo and does not need a key; if search is unavailable, the companion tells the model to flag uncertainty.

Screen access is opt-in. “Allow this session” lasts until the app closes; “Always allow” persists until screen access is stopped. In AI settings, choose a screen refresh rate from 1 to 120 FPS (default 30) and an AI coach interval from 5 seconds to 60 minutes (default 15 seconds). The capture rate is best-effort and depends on device performance. Screenshots are sent to the selected AI only for a question or an enabled AI coach check.

The optional Read Aloud button uses Windows' built-in speech engine offline. It does not need an API key.

## Desktop buddy and themes

Click **Show buddy** to open a small always-on-top buddy window. Drag it anywhere on the desktop; its position is saved. Choose Bee, Firefly, or Bot and rename the buddy in AI settings. The app includes ten themes: Midnight, Honey, Sky, Light, Forest, Ocean, Lavender, Sunset, Rose, and Neon.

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

