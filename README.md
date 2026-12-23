# ScholarDesk

A complete multi-user document question-answering application for the college project **RAG Using Llama3, LangChain, and ChromaDB**.

Upload PDF, Word (`.docx`), and UTF-8 text files. Ask questions, inspect source excerpts, select specific documents, revisit saved chats, and export conversations. Accounts have separate document collections and conversation histories.

The selected online mode uses your Windows computer as the host. ngrok gives other people an HTTPS link; Llama and document embeddings run locally through Ollama. A Cloudflare Tunnel launcher is included as an alternative. Your computer, app, tunnel, and internet connection must remain running. This is a temporary demonstration service, not independent cloud hosting.

## Start here

Read [SETUP.md](SETUP.md) for Windows installation and sharing instructions. The current computer has already been set up; on another computer, run Setup first.

**Verified sharing route:** ngrok with a free account. The public HTTPS homepage, account access, secure cookies, fictional document upload, real Llama answer with source retrieval, deletion, and logout all passed verification. After signing in to ngrok, double-click `Start-Ngrok.cmd` and paste your tunnel authtoken into its hidden local prompt. It is not saved to disk by the launcher. Keep the host and launcher running. See section 10 of the setup guide.

```powershell
powershell -ExecutionPolicy Bypass -File .\Setup.ps1
powershell -ExecutionPolicy Bypass -File .\Start-Online.ps1
```

The second command prints a public `https://...trycloudflare.com` link. Open it, create your own account, and upload files from `samples/`. No default credentials are shipped.

Stop sharing with Ctrl+C in the launcher, or run:

```powershell
powershell -ExecutionPolicy Bypass -File .\Stop-Online.ps1
```

## Components

| Component | Implementation |
|---|---|
| Browser interface | Responsive HTML, CSS, JavaScript; no external CDN or frontend build step |
| HTTP API | Python 3.12 and FastAPI |
| Generative model | `llama3.2:3b`, a compact model in the Llama 3 family |
| Embeddings | `nomic-embed-text` through Ollama |
| RAG pipeline | LangChain document splitting, embeddings, model integration, and Chroma integration |
| Vector storage | Local persistent ChromaDB; separate collection per user |
| Accounts and chats | SQLite with foreign keys and WAL mode |
| Authentication | Argon2 password hashes, opaque HTTP-only cookie sessions |
| Public sharing | ngrok, with a Cloudflare alternative, to the loopback-only application server |

## Project structure

```text
app/                 Configuration, database, authentication, RAG engine, HTTP routes
static/              Browser interface
samples/             Fictional TXT, DOCX, and PDF demonstration files
tests/               Automated API, isolation, extraction, and Chroma tests
docs/                College report, evaluation, diagrams, and demo instructions
Setup.ps1            Isolated dependency installation and model downloads
Start-Local.ps1      Preview on the host computer
Start-Online.ps1     Start the server and public tunnel
Stop-Online.ps1      Stop the processes belonging to this demo
requirements-lock.txt Fully pinned tested Python environment
```

Runtime folders `.venv/`, `data/`, `runtime/`, and downloaded connector executables are excluded from the source ZIP. Keep them out of public repositories. Stop the app before making a private backup of the whole `data/` directory; SQLite and Chroma must be backed up together.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

The automated tests include API ownership checks with a deterministic engine and an actual persistent Chroma test with deterministic embeddings. Separately, live Ollama integration checks passed for TXT, DOCX, PDF, source pages, a supported answer, and an unsupported question. See `docs/EVALUATION.md` for measured results and limitations. These small checks do not establish general answer accuracy.

## Constraints

Word means modern `.docx`; legacy `.doc`, OCR, handwritten pages, image interpretation, and encrypted PDFs are not supported. PDF citations include page numbers; Word/text citations identify passages because their page numbers are not stable. Accounts do not have email recovery. One model job runs at a time; other users wait up to 45 seconds for a turn, then receive a clear busy response and can retry. Document contents are untrusted reference material. Prompt instructions reduce injection risk but cannot guarantee the model will always comply.

Cloudflare Quick Tunnels are intended for testing and development, have no uptime guarantee, and change hostname when restarted. The verified ngrok route uses the account's assigned free development domain and is subject to free-plan quotas. Use the app with sample or non-sensitive documents: the tunnel provider transports the public web traffic, and the host administrator can read local stored data. It is account-isolated, not end-to-end encrypted.

## References

- [LangChain Ollama chat integration](https://docs.langchain.com/oss/python/integrations/chat/ollama)
- [LangChain Ollama embeddings](https://docs.langchain.com/oss/python/integrations/embeddings/ollama)
- [LangChain Chroma integration](https://docs.langchain.com/oss/python/integrations/vectorstores/chroma)
- [Ollama Llama 3.2 model](https://ollama.com/library/llama3.2)
- [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

Application source code is provided under the MIT license in `LICENSE`. Dependency and model licenses remain separate; consult their distributions before reuse.
