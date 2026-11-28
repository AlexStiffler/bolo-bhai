# Bolo Bhai

Bolo Bhai runs in the Windows tray and transcribes dictation with Faster-Whisper locally on a CPU or compatible NVIDIA GPU.

## Set up and run

Use 64-bit Python 3.12 on Windows with a microphone. Clone the repository or extract the source ZIP, then run these commands in PowerShell from the project folder. The model download needs internet once. Skip it if the multilingual `base` model is already cached.

```powershell
.\scripts\install.ps1
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-base')"
.\scripts\launch.ps1
```

Choose `base` under **Settings → Model** if you have an existing profile that uses another model. You can also point the app to an existing Faster-Whisper model folder. Local transcription works without an API key and can run offline after setup.

Open a blank Notepad document. Hold **Ctrl + Shift** until the widget appears, dictate, and release. Settings can switch to toggle mode and configure a different shortcut or language. For Hindi select **Hindi**. For mixed speech try **Automatic / Hinglish**, which uses Whisper's automatic language detection. The tray menu can start, stop, pause, cancel transcription, and exit.

If the target changes, Bolo Bhai shows the transcript for manual copying. Native Windows edit controls receive Unicode directly. Other controls can receive clipboard paste, with best-effort restoration if the clipboard sequence is unchanged. Native password and read-only controls are blocked when detected. Custom controls and elevated applications can limit insertion and field detection. Audio, transcripts, and usage history are not persisted. Recordings have a five-minute limit.

## NVIDIA GPU

In **Settings**, choose **NVIDIA GPU (CUDA)** under **Compute device**. Select **CPU** to switch back. The GPU uses the same cached model and offline processing. CUDA 12, cuBLAS, and compatible cuDNN 9 libraries must be available to the worker.

Leave **CUDA runtime** blank if the DLLs are already on PATH. Otherwise, enter a trusted local directory containing the DLLs or a directory with NVIDIA wheel folders under `nvidia/<package>/bin`. Bolo Bhai adjusts PATH only for its GPU worker. On this PC, Bolo Bhai reuses an existing local runtime. If that folder is moved, update the setting or select CPU. Bolo Bhai warms the cached model in the background and keeps it in GPU memory between dictations. The tray tooltip shows when the GPU is ready. Pausing or exiting releases the model. Cancelling an active transcription restarts and warms the worker again.

[Faster-Whisper GPU requirements](https://github.com/SYSTRAN/faster-whisper#gpu)

## Verify

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check .
```


## Offline writing

Open **Bolo Bhai → Settings → Writing mode**. **Raw** inserts the Whisper transcript with any dictionary corrections. **Professional**, **Casual**, **Technical**, and **Email** can apply spoken punctuation and line breaks locally. Try saying “new paragraph” or “नई लाइन”. Select **Italian** for a fixed Italian recognition language when needed.

Use **Local dictionary → Edit corrections** to add, remove, import, or export corrections. Each UTF-8 CSV row contains a spoken phrase and its replacement, such as `open ai,OpenAI`. Select **Save** in the main settings dialog to apply edits to dictation. The app stores the dictionary in your local settings.

For AI-assisted cleanup, enter the exact name of an already installed local Ollama model under **Ollama model**. **Custom** uses the instructions you enter in **Custom instructions** with that model. Bolo Bhai checks the model list on 127.0.0.1 before submitting text. Use Ollama in local-only mode if you require an offline setup. If the model is unavailable or times out, Bolo Bhai inserts the locally formatted text. Leave the model field blank to use the built-in formatter. [Ollama API](https://docs.ollama.com/api/generate)

On this PC, portable Ollama and its Qwen3 4B model are stored under `.ollama-local` on D:. With the Ollama model field set, the regular launch script starts the project-local server on `127.0.0.1:11434` with cloud features disabled. Keep `.ollama-local` out of source ZIPs. [Ollama local-only mode](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

## Desktop dashboard

Open **Open dashboard** from the tray menu or double-click the tray icon. **Dictation** lets you choose a microphone, model, language, and shortcut. If a selected input is unavailable, reselect it or use **Windows default input**. **Writing** holds the dictionary and Ollama settings. **App profiles** overrides the writing mode by executable name. Browser rules apply to the entire browser. Bolo Bhai reads the target application's executable identity without inspecting document contents or URLs.

**Overview** shows counts for the current session. Saving cumulative counts and launching at Windows sign-in are optional settings. **History** saves transcripts only when enabled, retains the latest 100, and lets you copy or clear them. Turning off history stops new entries. Use **Clear saved history** to delete existing entries. Bolo Bhai never saves the audio.

## Optional OpenAI polishing

In **Open dashboard → Writing**, choose **Professional**, set **Polishing provider** to **OpenAI**, and use **Set key…** to store your project credential in Windows Credential Manager. Save the dashboard to enable the provider. Whisper audio processing stays local. OpenAI receives transcript text and editing instructions and requires internet and API billing. The app uses gpt-4.1-mini, requests no response storage, checks that the edit preserves recognized words, and uses locally formatted text if the request fails or takes longer than six seconds. Recipients can use their own credentials. Built-in and Ollama remain available for offline use.

## Tray-only use and managed distribution

Normal launches show the tray icon and the small dictation widget. On an unmanaged owner installation, launch with the --dashboard argument to open setup. The owner PC uses its saved Windows credential in OpenAI mode.

A distributed installation can use owner-managed cleanup by placing an ignored managed-cleanup.json beside the app with endpoint set to the HTTPS /cleanup URL and access_token set to a unique random alphanumeric token of at least 32 characters. This token authorizes that installation only. Keep the OpenAI key in the relay host's secret store. Do not include it in the app, installer, or managed config.

Run the relay with python -m server.cleanup_relay on the host, behind an HTTPS reverse proxy to 127.0.0.1:8766. Set FLOW_AI_RELAY_TOKEN_HASHES to the whitespace-separated SHA-256 hex digests of authorized installation tokens. Inject OPENAI_API_KEY through the host secret manager. On an owner-operated Windows host, the relay can instead read the saved Windows credential for the account running it. Configure persistent abuse and budget controls on the host before a public rollout. The relay is not deployed by the app.

**Ctrl + Shift** also starts push-to-talk when held by itself for about a quarter of a second. Release both keys to finish. A third key cancels the modifier-only gesture so other Ctrl+Shift shortcuts can still work.

## Portable Windows test release

Send BoloBhai-Portable-x64.exe to testers. On first launch it unpacks an included copy into the user's LocalAppData folder and starts the tray app. It starts faster on subsequent runs. An extracted copy of BoloBhai-Windows-x64.zip provides the same app if a file-transfer service blocks EXE attachments. The recipient can open BoloBhai.exe in that folder. Leave the entire extracted folder together.

The build defaults to CPU, bundled Whisper base and the built-in formatter. It contains no owner profile, OpenAI credential or relay token. Python, Ollama, internet, and a separate model install are unnecessary for the recipient. Use 64-bit Windows with a microphone. The binaries are unsigned. To build locally, install PyInstaller in the development environment and run scripts/build.ps1 with the cached Whisper base model or pass -ModelPath.
