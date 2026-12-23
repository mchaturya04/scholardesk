# Windows setup and online sharing

## 1. Requirements

- Windows 10/11, 64-bit, and a modern browser.
- Python **3.12, 64-bit**, from [python.org](https://www.python.org/downloads/windows/). Enable the Python launcher during installation. The pinned environment was tested on Python 3.12.
- [Ollama for Windows](https://ollama.com/download/windows). Open Ollama once after installation.
- Around 16 GB RAM is a practical target for the selected 3B model. This application was tested on a computer with approximately 16 GB physical memory. GPU acceleration is optional; speed depends on hardware.
- Allow several GB of disk space for the Python environment, approximately 2.3 GB of model downloads, and additional space for uploaded content and vectors. Internet is required for installation and public sharing.

All selected software can be used without a paid API or hosting subscription for this demo. Electricity and your internet service are still required. Model and dependency licenses apply.

## 2. Install once

Extract the source ZIP to a folder you can write to. In File Explorer, open that folder, right-click, and choose **Open in Terminal**. Run:

```powershell
powershell -ExecutionPolicy Bypass -File .\Setup.ps1
```

This command uses a process-scoped execution policy; it does not change the machine's policy. It creates `.venv`, installs `requirements-lock.txt`, downloads `llama3.2:3b` and `nomic-embed-text` into Ollama's model cache, and downloads the official 64-bit Cloudflare connector into `tools/`.

If Python is installed in a nonstandard location:

```powershell
powershell -ExecutionPolicy Bypass -File .\Setup.ps1 `
  -PythonExe 'C:\Path\To\Python312\python.exe'
```

On the computer where this project was built, these installation steps have already been completed in the supplied `ScholarDesk` folder. The portable ZIP intentionally omits installed dependencies and downloaded executables.

## 3. Optional local preview

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-Local.ps1
```

Open `http://127.0.0.1:8000` and create an account. Stop the preview with Ctrl+C before starting online mode. Local and online mode use the same saved account and document database.

## 4. Share with classmates

Keep Ollama running, then run:

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-Online.ps1
```

Copy the printed `https://...trycloudflare.com` URL. Share that URL with your classmates. Each person creates their own account and sees their own library and conversations. They need only a browser, not Python or Ollama.

A new temporary hostname can take a few minutes to become reachable. If the first visit reports a DNS error, wait briefly and retry the same link before restarting the tunnel.

Keep the launcher running and the computer awake. The link stops when the server, tunnel, internet, or computer stops. A new run normally creates a new hostname. Accounts and documents persist on the host across restarts. The latest URL is also saved to `runtime/public-url.txt`.

Use the **HTTPS public link** in online mode. Session cookies are marked Secure in that mode. A login from local preview does not automatically log you into the public hostname. No router port forwarding or public access to Ollama is needed. Only port 8000 is forwarded through the tunnel; Ollama remains local.

## 5. First demonstration

1. Open the public link and choose **Create account**. Use a username of 3-32 letters, numbers, or underscores and a password of 10-128 characters.
2. Upload `samples/campus-handbook.txt`, `samples/research-policy.docx`, and `samples/course-outline.pdf`. Wait for ready passages to appear.
3. Ask: **When does the campus library close on weekdays?** Expected fact: 8 PM.
4. Click an inline citation or **View source excerpts** to inspect the evidence.
5. Select the PDF checkbox and ask: **What percentage is the final project worth?** Expected fact: 40%, with page 1 in the source card.
6. Clear selections and ask: **What is the Horizon Scholarship award amount in dollars?** The sample does not specify an amount; the assistant should acknowledge the missing information.
7. Open the same public URL in another browser profile or private window, create a second account, and confirm its library is empty.
8. Return to the first account, reopen a conversation, and use **Export chat**.

The sample policies are fictional and should not be presented as real college rules.

## 6. Stop and restart

Press Ctrl+C in the online launcher, or from another terminal in the application folder run:

```powershell
powershell -ExecutionPolicy Bypass -File .\Stop-Online.ps1
```

The stop command verifies recorded processes belong to this application before ending their process trees. It leaves Ollama and saved application data intact. Restart `Start-Online.ps1` to obtain a new URL.

## 7. Configuration and data

Copy `config.example.ps1` to `config.ps1` to override model names or registration. Scripts load that file automatically. To close account creation after your classmates have registered, set `$env:REGISTRATION_OPEN = 'false'` in `config.ps1`, then restart the app. Existing accounts can still sign in.

The standard models are `llama3.2:3b` and `nomic-embed-text`. You can choose `llama3:8b` for an original Llama 3 model if your course specifically requires it: download it with `ollama pull llama3:8b`, set `CHAT_MODEL` accordingly, and restart. It uses more resources. Never change `EMBED_MODEL` after indexing without using a new empty `DATA_DIR`; embeddings from different models are not interchangeable.

The app stores password hashes, session-token hashes, document metadata, and chats in `data/scholardesk.sqlite3`; extracted document chunks and embeddings live under `data/chroma/`. Original uploaded file bytes are not retained. PDFs are cited by extracted page number. DOCX paragraphs and tables are supported; headers, footnotes, and text in images are outside this implementation.

Deleting a document removes its index and saved source excerpts. Past generated answers remain in their chats until those chats are deleted. Stop the app before backing up the entire `data/` directory, and keep the backup private. There is no self-service password reset or account administration screen in this college demo. The host operator can manage the local files; do not upload sensitive real-world documents.

## 8. Troubleshooting

| Problem | Action |
|---|---|
| Python cannot be found | Install Python 3.12 with its launcher; reopen Terminal. Use `-PythonExe` if needed. |
| Ollama not reachable | Open the Ollama desktop application, or run `ollama serve` in a separate terminal. |
| Model missing | Run `ollama pull llama3.2:3b` and `ollama pull nomic-embed-text`. |
| Port 8000 already in use | Stop the existing local or online launcher; do not run both simultaneously. |
| AI busy | One model job runs at a time. Requests wait up to 45 seconds for a turn; if you still see this, retry. |
| Search was upgraded | The document was indexed by an older version. Delete the entry and upload the file again. |
| First answer is slow | Ollama may need to load the model. Keep prompts short and avoid other memory-heavy apps. |
| No readable text in PDF | The PDF may be scanned. Apply OCR with a separate tool before uploading. |
| Word file rejected | Use `.docx`, not legacy `.doc`; remove password protection and reduce file size. |
| Failed document entry | Fix Ollama/model availability, delete the failed entry, and upload again. |
| Public link unavailable | Check the host and tunnel. Restart sharing if needed; Quick Tunnels have no uptime guarantee. |
| Company network blocks tunnel | Try an approved network that permits Cloudflare Tunnel. Do not disable security controls. |
| Tunnel config conflict | An existing `~/.cloudflared/config.yaml` can interfere with Quick Tunnels; use the official troubleshooting guidance and preserve your existing configuration. |
| Server starts then exits | Read `runtime/server.err.log`; verify packages and model names. |
| Forgotten password | This demo has no recovery flow. Create a new account or ask the host operator for help; do not edit password hashes manually. |

Limits: 100 accounts per host; 30 files per account; 10 MB per file; 200 PDF pages; 300,000 extracted characters per file; 100 conversations per account; 100 question/answer turns per conversation. Uploads and sign-ins are rate-limited. Quick Tunnels also impose their own limits and do not support SSE; this app uses ordinary HTTP responses.

## 9. Run the automated tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

The installed locked environment includes pytest. Model-independent tests use a deterministic engine; one test checks actual persistent Chroma with deterministic embeddings. Real Llama evaluation results are documented separately in `docs/EVALUATION.md`.

Reference: [Cloudflare Quick Tunnel setup and limitations](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).

## 10. ngrok sharing with a free account

The ngrok route was verified over public HTTPS: account access, secure cookies, document upload, a real Llama answer with retrieved sources, deletion, and logout passed. Use this route for the current demonstration. Account-free Cloudflare sharing is also included, but its replacement endpoints did not pass public-access verification during delivery.

1. Sign in or create a free account at [ngrok](https://dashboard.ngrok.com/signup). Select the free plan; no paid subscription is needed for this route, and usage quotas apply.
2. Run `Setup-Ngrok.ps1` if `tools/ngrok.exe` is absent. It downloads the official Windows client. The client has already been installed on the current computer.
3. Stop any existing local/Cloudflare demo with `Stop-Online.ps1` or Ctrl+C. Ports 8000 and 4040 must be available.
4. Open the [authtoken page](https://dashboard.ngrok.com/get-started/your-authtoken) in your own signed-in browser. Do not paste the token into chat or include it in your submission.
5. Double-click `Start-Ngrok.cmd`, or run the command below. Paste the tunnel authtoken into its hidden local prompt. The launcher passes it only to the ngrok process and does not write it to disk. You must enter it again on a later launch unless you supply the process environment variable yourself.

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-Ngrok.ps1
```

The launcher prints the HTTPS URL and saves it in `runtime/public-url.txt`. Visitors may see ngrok's free-plan warning page before the application; they can inspect the destination and choose to visit your demo. The browser API includes the provider's documented header so its JSON requests do not receive that warning HTML. Traffic inspection is disabled in the launcher. Cloud traffic still passes through the provider; use fictional or non-sensitive documents.

Keep the host and launcher running. Use Ctrl+C or `Stop-Online.ps1` to stop. The account's assigned free development domain is subject to ngrok's plan limits. This does not make the app independently hosted.

