# ScholarDesk

A complete multi-user document question-answering application for the college project **RAG Using Llama3, LangChain, and ChromaDB**.

**It checks its own answers.** Every sentence is compared with your files, marked, and linked to the exact line behind it. If a sentence is not in your files, the app says so.

## What it does

- **Ask** questions about PDF, Word (`.docx`), and UTF-8 text files. Answers appear word by word, and you can stop them.
- **See the evidence.** A citation opens the real PDF page with the source line marked.
- **Get sums right.** For "which bill is higher, and by how much?", the model finds the amounts and the code does the subtraction.
- **See how it searched.** Each answer can show which passages were found by meaning, which by keyword, and how the two lists were merged.
- **Compare** two to four documents in a table. Each cell is checked, and missing facts say *Not stated*.
- **Study** with a quiz or flashcards. Questions that the source does not back are thrown away.
- **Measure** the quality. A repeatable test compares this version with the first one, and the **Quality** page shows the result.
- **Share it with a class.** Each account has its own files and chats. When several people ask at once, everyone sees their place in line.

The selected online mode uses your Windows computer as the host. ngrok gives other people an HTTPS link; Llama and document embeddings run locally through Ollama. A Cloudflare Tunnel launcher is included as an alternative. Your computer, app, tunnel, and internet connection must remain running. This is a temporary demonstration service, not independent cloud hosting.

## Start here

Read [SETUP.md](SETUP.md) for Windows installation and sharing instructions. The current computer has already been set up; on another computer, run Setup first.

**Sharing route:** ngrok with a free account. With the first version, the public HTTPS homepage, account access, secure cookies, fictional document upload, real Llama answer with source retrieval, deletion, and logout all passed verification. After signing in to ngrok, double-click `Start-Ngrok.cmd` and paste your tunnel authtoken into its hidden local prompt. It is not saved to disk by the launcher. Keep the host and launcher running. See section 10 of the setup guide.

```powershell
powershell -ExecutionPolicy Bypass -File .\Setup.ps1
powershell -ExecutionPolicy Bypass -File .\Start-Online.ps1
```

The second command prints a public `https://...trycloudflare.com` link. Open it, create your own account, and choose **Add the sample files**. No default credentials are shipped.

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
| Keyword search | BM25, merged with the meaning search by reciprocal rank fusion |
| Sentence check | Number and name matching, closest-line search, then Llama as judge |
| Page view | PDFium through `pypdfium2` |
| Accounts and chats | SQLite with foreign keys and WAL mode |
| Authentication | Argon2 password hashes, opaque HTTP-only cookie sessions |
| Public sharing | ngrok, with a Cloudflare alternative, to the loopback-only application server |

## Project structure

```text
app/                 The server
  main.py              HTTP routes and request protection
  security.py, db.py   Accounts, sessions, rate limits, SQLite
  library.py, originals.py, extraction.py   Adding, reading, and deleting documents
  retrieval.py         Question planning, keyword search, merging the rankings
  rag.py, prompts.py   Search, answer, and stream
  grounding.py, verifier.py, sums.py        Check each sentence and do the sums
  pageview.py          Draw a PDF page and find a quote on it
  compare.py, study.py Comparison tables, quizzes, and flashcards
  jobs.py, streaming.py   The waiting line and live answers
static/              Browser interface (no build step, no outside scripts)
samples/             Invented TXT, DOCX, and PDF files for the demo
tests/               Automated tests
evals/               Test questions and the quality measurement
docs/                Report, evaluation, diagrams, demo guide, slides, and script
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

198 Python tests and 10 browser-code tests pass. The Python tests cover 95% of the server code. They use stand-in models, so they check the software and not the quality of the answers.

On 40 questions kept aside for testing, this version answered 37 correctly and the first version 35 (middle of three runs). Every answer in this version cites a source, compared with 68% before. The sentence check caught 19 of 21 planted mistakes. The test is small and uses invented files. See `docs/EVALUATION.md` for the method, the wrong answers, and the limits.

## Constraints

Word means modern `.docx`; legacy `.doc`, OCR, handwritten pages, image interpretation, and encrypted PDFs are not supported. PDF citations include page numbers; Word/text citations identify passages because their page numbers are not stable. Accounts do not have email recovery. One model job runs at a time; other users wait in line and see their place. Document contents are untrusted reference material. Prompt instructions reduce injection risk but cannot guarantee the model will always comply. A green mark means that a sentence matches your file. It does not mean that the file is right, and the check itself can be wrong.

Cloudflare Quick Tunnels are intended for testing and development, have no uptime guarantee, and change hostname when restarted. The verified ngrok route uses the account's assigned free development domain and is subject to free-plan quotas. Use the app with sample or non-sensitive documents: the tunnel provider transports the public web traffic, and the host administrator can read local stored data, including uploaded PDFs. It is account-isolated, not end-to-end encrypted.

## References

- [LangChain Ollama chat integration](https://docs.langchain.com/oss/python/integrations/chat/ollama)
- [LangChain Ollama embeddings](https://docs.langchain.com/oss/python/integrations/embeddings/ollama)
- [LangChain Chroma integration](https://docs.langchain.com/oss/python/integrations/vectorstores/chroma)
- [Ollama Llama 3.2 model](https://ollama.com/library/llama3.2)
- [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

Application source code is provided under the MIT license in `LICENSE`. Dependency and model licenses remain separate; consult their distributions before reuse.
