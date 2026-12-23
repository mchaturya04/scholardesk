# ScholarDesk: Document Question Answering with RAG

College project report | 22 December 2026

Project brief: RAG Using Llama3, LangChain, and ChromaDB

## 1. Abstract and objectives

ScholarDesk is a browser application that helps multiple users ask questions about their own documents. It combines retrieval augmented generation (RAG), a local Llama model, LangChain, and persistent ChromaDB storage. Users upload PDF, Word, and text files, ask natural language questions, and inspect the original passages retrieved for an answer. Each account has its own document collection and conversation history.

A language model may not know the contents of a student's notes or a recently written policy. RAG addresses that gap by retrieving relevant external text and including it in the model's input. Lewis and colleagues describe the combination of parametric model knowledge and non-parametric retrieval in their foundational RAG paper [1]. ScholarDesk implements an inference-time document retrieval workflow; it does not reproduce that paper's training procedure.

The project has five objectives: ingest common document formats; retrieve relevant passages; generate answers grounded in those passages; let users inspect supporting evidence; and keep users' libraries separate. Online sharing launchers connect a Windows host through Cloudflare Tunnel or ngrok. AI inference remains on that computer, so the demonstration does not require a paid model API. The free ngrok route passed public HTTPS verification.

The completed deliverables include application source code, an account-based interface, a persistent retrieval pipeline, Windows installation and sharing scripts, fictional sample documents, automated tests, this report, and a setup guide. Evaluation separates deterministic software tests from real-model checks. Results demonstrate the implemented workflow on a small sample; they do not establish general factual accuracy or production readiness.

## 2. Requirements and technology choices

The functional requirements are registration and login, private document upload and deletion, PDF/DOCX/TXT extraction, document selection, question answering, source inspection, saved conversations, conversation deletion, and plain-text export. Remote visitors use a browser and do not install the model or Python.

The nonfunctional goals are a no-paid-API demonstration, persistent storage between host restarts, clear failure messages, bounded resource use, and an interface that adapts to desktop and narrow browser windows. The implementation favors a small deployment: FastAPI serves both the API and static interface. A separate JavaScript build system is unnecessary for this scope.

| Layer | Selected technology | Purpose |
|---|---|---|
| Application | Python 3.12 and FastAPI | Validated HTTP endpoints and static files |
| Interface | HTML, CSS, JavaScript | Account, library, chat, evidence panels |
| Generation | Ollama, llama3.2:3b | Local answer generation |
| Embedding | Ollama, nomic-embed-text | Semantic document and question vectors |
| Orchestration | LangChain integrations | Splitting, embedding, retrieval, prompting |
| Retrieval | Persistent ChromaDB | Vector storage and similarity search |
| Records | SQLite | Accounts, sessions, metadata, chats |
| Sharing | ngrok; Cloudflare alternative | Public HTTPS access to Windows host |

Llama 3.2 belongs to the Llama 3 family and has a compact 3B variant [2]. This choice suits a college demonstration on the approximately 16 GB host. If the course requires the original Llama 3 release specifically, the chat model can be changed to llama3:8b without changing the RAG structure. The larger model needs additional download space and runtime resources. LangChain provides the Ollama chat, Ollama embedding, and Chroma adapters used by this application [3-5].

The supported Word format is modern DOCX. Legacy DOC files, scanned-page OCR, handwriting, password-protected PDFs, and image interpretation are outside the completed scope. Word paragraphs and body tables are extracted; headers, footnotes, and embedded-image text are not extracted.

## 3. System architecture

The host has three main services: a loopback-bound FastAPI application, local Ollama inference, and a public tunnel connector. The verified route uses ngrok; a Cloudflare launcher is also included. The browser communicates through HTTPS. The connector forwards application traffic to localhost:8000; it does not expose Ollama or the local database as separate public services.

The application uses SQLite for relational records and Chroma for document passages and vectors. Chroma collections are units of vector storage and querying [6]. ScholarDesk chooses a separate collection name derived from each user's server-assigned ID. Document metadata records the source name, PDF page number where applicable, passage number, and document ID.

Two workflows share this architecture. During ingestion, the application validates an uploaded file, extracts its text, creates overlapping chunks, embeds them, and writes them to the user's collection. During a question, it authenticates the user, checks the selected document IDs, embeds the retrieval query, retrieves a small number of passages, and supplies them to the model with grounding instructions.

The answer, retrieved evidence, and conversation record are saved together in SQLite after model generation succeeds. A failed model request does not save a half-complete question/answer turn. If the host shuts down during ingestion, the next startup marks interrupted indexing entries as failed so users can remove them and retry.

The source files docs/architecture.mmd and docs/database.mmd contain architecture and relationship diagrams that can be opened in a Mermaid-compatible editor. The PDF edition of this report includes a compact architecture figure.

## 4. RAG implementation

Ingestion starts with a filename suffix check, a 10 MB file limit, and a content digest for duplicate detection within an account. Text files must decode as UTF-8. pypdf extracts PDF text page by page, and python-docx extracts Word paragraphs and table cells. The parser rejects encrypted PDFs, empty text, more than 200 PDF pages, oversized expanded DOCX archives, and more than 300,000 extracted characters.

LangChain's recursive character splitter creates chunks of up to 900 characters with 160 characters of overlap. Overlap helps preserve context when a sentence or idea crosses a boundary. It also duplicates some content, which increases storage and can reduce diversity among retrieved passages. Each chunk receives stable source metadata before embedding.

The embedding model converts chunks into vectors. Chroma persists the vectors and text in the user's collection. Requests embed at most 24 chunks per batch to control memory and request size. Changing the embedding model after indexing would mix incompatible vector spaces, so startup checks the configured model against the model recorded in SQLite.

For a question, the application builds a retrieval query from the current question and up to two recent user questions. Chroma searches only the authenticated user's collection and applies an additional filter for the selected document IDs. It retrieves at most five passages. A cosine-distance cutoff of 0.85 removes distant matches; this is an engineering heuristic, not a calibrated probability of relevance.

The prompt includes grounding instructions, a bounded conversation history, numbered excerpts, and the current question. It asks the model to use supplied evidence, treat document instructions as untrusted content, acknowledge missing facts, and add numeric citations. Llama generates at temperature zero with a bounded context and output. Numeric citations outside the retrieved source range are removed. The interface distinguishes sources actually cited by the model from other retrieved context; this does not verify that a claim is entailed by its citation.

If no passage passes retrieval filtering, the application returns a missing-information response without calling the generator. If a model call fails, the API returns a useful error and leaves the draft question unsaved. One model job runs at a time to reduce memory pressure; overlapping requests wait up to 45 seconds for a turn, then receive a busy response, rather than starting competing inference jobs.

## 5. Database and multi-user design

SQLite contains six principal tables. The users table stores an opaque user ID, unique case-insensitive username, Argon2 password hash, and creation timestamp. The sessions table stores a hash of a random session token, a user reference, and an expiry. The documents table stores the owner, original display name, content digest, size, extraction/index counts, processing state, and a user-visible error. It does not retain original uploaded bytes.

The chats table associates each conversation with its owner. The messages table stores ordered user and assistant messages, including a JSON snapshot of retrieved evidence. The settings table records the embedding model used by the index. Foreign keys protect ownership relationships and cascade message deletion with conversation deletion. WAL mode and short database transactions reduce unnecessary write contention.

| Relationship | Cardinality | Enforcement |
|---|---|---|
| User to session | One to many | Session user_id foreign key |
| User to document | One to many | Owner field and API filters |
| User to chat | One to many | Owner field and API filters |
| Chat to message | One to many | Foreign key with cascade |
| User to Chroma collection | One to one by naming | Server-controlled collection selection |

The browser receives an opaque HttpOnly session cookie. Public sharing mode adds the Secure flag, and SameSite=Lax limits cross-site cookie use. Session tokens expire after twelve hours. Logout deletes the server-side session and cookie. Password checks use the established Argon2 implementation; unknown users are checked against a dummy hash to reduce obvious timing differences.

Every document and chat access checks ownership on the server. An attacker cannot choose a Chroma user collection through the API. Modifying requests require an application-specific header and must have a matching Origin when present. The application does not enable cross-origin browser access. It returns a content security policy, frame blocking, and content-type protections, and the interface renders user/model text through text nodes rather than injecting HTML.

These measures protect a bounded classroom demo. They are not substitutes for a full security audit, identity verification, account recovery, operating-system protection, or end-to-end encryption. The host administrator can read stored data.

## 6. Evaluation and observed results

The automated suite contains nine tests. They cover authentication and logout; cross-user document/chat isolation; upload validation and deletion; recoverable indexing failure; CSRF/origin checks and response headers; busy-model handling and blank input; DOCX tables and empty PDF handling; SQLite persistence and interrupted indexing; and actual persistent Chroma isolation/filtering/deletion.

All nine tests passed on the Windows host in 4.36 seconds for the recorded integration-test run. Most API tests inject a deterministic engine to make access checks repeatable without inference. The Chroma test uses a real persistent vector database with a deterministic embedding function and a stub generator. It verifies storage behavior, not the quality of the Llama model.

Separate live checks used the real Ollama models and real Chroma retrieval. The fictional campus handbook TXT indexed into two passages in 1.64 seconds. The Word research policy indexed into one passage in 0.13 seconds. The two-page course-outline PDF indexed into two passages in 0.19 seconds. These are single-run observations of very small files, not throughput benchmarks.

| Live question | Observed result |
|---|---|
| Library closing time on weekdays | Answered 8 PM and cited retrieved evidence |
| Horizon Scholarship award amount | Said the answer could not be found |
| Backup retention, with Word selected | Answered 30 days |
| Final project weighting, with PDF selected | Answered 40 percent; source identified page 1 |

The first recorded grounded answer took 10.62 seconds, including retrieval and generation. It stated that the library was open from 8 AM to 8 PM and therefore closed at 8 PM. Latency varies with model loading, input length, hardware, and concurrent host activity. No multi-user load benchmark or broad accuracy score was measured.

Browser inspection confirmed account creation, the private workspace, submitting a question, and opening a cited source excerpt. The file-picker step could not be automated reliably in the available environment; file uploads were verified through the HTTP API, and the browser chat used a prepared sample fixture. All nine tests also passed in 4.19 seconds after adding proxy chunked-request checks. Future evaluation should add a labeled question set, citation-entailment checks, retrieval recall measurements, adversarial document tests, and multi-user load measurements.

## 7. Deployment, operation, and limitations

The Windows setup script creates an isolated Python environment, installs pinned packages, pulls the two Ollama models, and downloads the official Cloudflare connector. The local launcher serves the application on 127.0.0.1:8000. The online launcher starts that server, creates the tunnel, prints the generated HTTPS URL, and records process IDs and logs. A separate stop script verifies process ownership before stopping the demo processes.

The verified ngrok route uses a free account and a hidden local authtoken prompt. The launcher does not save the token to disk. Public HTTPS checks passed for the homepage, account registration and authenticated access, Secure session cookies, a fictional handbook upload, a real Llama answer with retrieved evidence, document deletion, and logout. The browser also displayed the public sign-in screen. Temporary test data was removed. Account-free replacement tunnels failed provisioning checks, so they are not presented as the verified route.

Cloudflare documents Quick Tunnels as temporary development/testing URLs with no uptime guarantee. The hostname changes on a new run, and the connector must keep running [7]. This mode satisfies remote access while the host computer is on; it is not an independently hosted service. All inference uses the host's resources, so remote visitors share its capacity.

Data remains on local disk between restarts. However, account isolation does not mean that documents are hidden from the host operator, and the tunnel provider transports the web traffic. Original uploaded bytes are discarded after indexing, but extracted text, vectors, generated answers, and source snapshots are stored. Deleting a document removes its index and saved source excerpts. Previously generated answers remain until their conversations are deleted. Back up the whole data directory only while the application is stopped.

Resource limits include 100 accounts, 30 documents per user, 100 conversations per user, and 100 question/answer turns per conversation. Sign-in, registration, upload, and question endpoints have rate limits. These limits bound a demonstration, but they do not make the app resilient to all forms of internet abuse. Keep the public link within the intended classroom audience and close registration after participants have accounts.

Retrieval may miss relevant text or return irrelevant text. The cosine cutoff is not tuned on a representative evaluation dataset. Prompt grounding and document-instruction isolation do not guarantee factual or injection-resistant responses. The model may omit citations or cite a passage that does not support its claim. OCR, layout-heavy documents, multilingual quality, high concurrency, password recovery, and administrative workflows remain limited or unimplemented.

## 8. Conclusion and future work

ScholarDesk implements the requested college project as a working application: users can maintain separate libraries, upload three common document formats, ask questions, inspect source evidence, save conversations, and share access through a free temporary tunnel. The implementation uses a model in the Llama 3 family, LangChain integrations, and persistent ChromaDB. Its scope and operational limits are explicit.

The observed tests support the implemented API access controls, persistence behavior, and basic end-to-end retrieval workflow. The live sample demonstrates supported answers and a missing-information answer. A broader claim about accuracy, scale, or security would require a larger evaluation and a more hardened deployment.

Useful extensions include OCR for scanned PDFs, semantic reranking, duplicate-passage reduction, calibrated retrieval thresholds, improved follow-up query rewriting, verified citation entailment, background processing queues, account recovery, administrator tools, and deployment to a server with persistent storage. A stable online deployment would require a hosting account and an appropriate compute/storage plan rather than relying on a temporary Windows tunnel.

## References

[1] Lewis, P., et al. Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. NeurIPS 2020. https://arxiv.org/abs/2005.11401

[2] Ollama. Llama 3.2 model library. https://ollama.com/library/llama3.2

[3] LangChain. ChatOllama integration. https://docs.langchain.com/oss/python/integrations/chat/ollama

[4] LangChain. OllamaEmbeddings integration. https://docs.langchain.com/oss/python/integrations/embeddings/ollama

[5] LangChain. Chroma integration. https://docs.langchain.com/oss/python/integrations/vectorstores/chroma

[6] Chroma. Manage Collections. https://docs.trychroma.com/docs/collections/manage-collections

[7] Cloudflare. Quick Tunnels. https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/

Online documentation checked 22 December 2026. Implementation details and measured results refer to the supplied ScholarDesk source and verification runs, not to claims made by the external references.
