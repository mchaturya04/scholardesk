# ScholarDesk: Document Question Answering with RAG

College project report | 23 December 2026 (second version)

Project brief: RAG Using Llama3, LangChain, and ChromaDB

## 1. Abstract and objectives

ScholarDesk is a browser application that lets several people ask questions about their own documents. It uses retrieval augmented generation (RAG), a local Llama model, LangChain, and persistent ChromaDB storage. Users upload PDF, Word, and text files and ask questions in plain language. Each account has its own documents and conversations.

A language model does not know the contents of a student's notes or a recent bill. RAG closes that gap: it finds relevant text and gives it to the model with the question. Lewis and colleagues describe this combination of model knowledge and retrieval in their original RAG paper [1]. ScholarDesk retrieves documents when a question is asked. It does not reproduce that paper's training method.

RAG alone does not make answers trustworthy. A small model still mixes up facts, invents missing ones, and gets sums wrong, and it sounds just as sure when it does. The central idea of this version is that **the application checks its own answers**. Every sentence is compared with the documents, marked, and linked to the exact line behind it.

The project has six objectives:

1. Read common document formats.
2. Find the right passages, for narrow questions and for questions about the whole library.
3. Answer only from those passages.
4. Check each sentence and show the evidence on the real page.
5. Keep each user's library separate.
6. Measure the quality of the system instead of claiming it.

The deliverables are the source code, Windows setup and sharing scripts, invented sample documents, automated tests, a repeatable quality measurement, this report, and a setup guide.

## 2. Requirements and technology choices

The functional requirements are registration and login, private document upload and deletion, PDF/DOCX/TXT extraction, document selection, question answering with checked sentences, viewing the source page, comparing documents, study questions, saved conversations, conversation deletion, and export. Remote visitors use a browser and do not install the model or Python.

The nonfunctional goals are a no-paid-API demonstration, persistent storage between host restarts, clear failure messages, bounded resource use, and an interface that adapts to desktop and narrow browser windows. The implementation favors a small deployment: FastAPI serves both the API and static interface. A separate JavaScript build system is unnecessary for this scope.

| Layer | Selected technology | Purpose |
|---|---|---|
| Application | Python 3.12 and FastAPI | Validated HTTP endpoints and static files |
| Interface | HTML, CSS, JavaScript | Account, library, chat, evidence panels |
| Generation | Ollama, llama3.2:3b | Local answer generation |
| Embedding | Ollama, nomic-embed-text | Semantic document and question vectors |
| Orchestration | LangChain integrations | Splitting, embedding, and calls to the models |
| Search by meaning | Persistent ChromaDB | Vector storage and similarity search |
| Search by keyword | BM25, written for this project | Exact names, codes, and amounts |
| Page view | PDFium through pypdfium2 | Draws a PDF page and finds a quote on it |
| Records | SQLite | Accounts, sessions, metadata, chats |
| Sharing | ngrok; Cloudflare alternative | Public HTTPS access to Windows host |

Llama 3.2 belongs to the Llama 3 family and has a compact 3B variant [2]. This choice suits a college demonstration on the approximately 16 GB host. If the course requires the original Llama 3 release specifically, the chat model can be changed to llama3:8b without changing the RAG structure. The larger model needs additional download space and runtime resources. LangChain provides the Ollama chat, Ollama embedding, and Chroma adapters used by this application [3-5].

The supported Word format is modern DOCX. Legacy DOC files, scanned-page OCR, handwriting, password-protected PDFs, and image interpretation are outside the completed scope. Word paragraphs and body tables are extracted; headers, footnotes, and embedded-image text are not extracted.

## 3. System architecture

The host computer runs three services: a FastAPI application that listens only on the local address, Ollama for the models, and a tunnel connector. The verified route uses ngrok, and a Cloudflare launcher is also included. The tunnel forwards application traffic to localhost:8000. Ollama and the database are never exposed.

SQLite holds accounts, sessions, document records, and conversations. Chroma holds passages and vectors, with a separate collection for each user [6]. Uploaded PDFs are kept on disk so that a citation can open the real page.

**When a file is uploaded**, the application checks it, extracts the text, splits it into overlapping passages, embeds them, and stores them in the user's collection.

**When a question is asked**, the application does the following:

1. Identifies the user and checks that they own the selected documents.
2. Plans the search. It decides whether the question is broad, names particular files, or continues the conversation.
3. Searches by meaning and by keyword, then merges the two rankings.
4. Waits in line for the model, and shows the user their place.
5. Streams the answer word by word.
6. Checks every sentence, repairs missing citations, and marks the result.

The answer, its evidence, and the check results are saved together after the answer is finished. An answer that is stopped or fails is not saved. If the host shuts down during an upload, the next start marks that document as failed so it can be removed and added again.

The files docs/architecture.mmd and docs/database.mmd contain the diagrams and open in any Mermaid editor.

## 4. RAG implementation

### 4.1 Reading documents

An upload must have a supported extension and be at most 10 MB. A content digest detects duplicates within an account. Text files must be UTF-8. pypdf extracts PDF text page by page, and python-docx extracts Word paragraphs and tables. The parser rejects encrypted PDFs, empty text, more than 200 PDF pages, oversized expanded DOCX archives, and more than 300,000 characters.

LangChain's recursive splitter makes passages of up to 900 characters with 160 characters of overlap. The overlap keeps an idea together when it crosses a boundary. The embedding model expects a different prefix for documents and for questions, so the application adds them. Vectors stored by the first version are rebuilt the first time they are used.

### 4.2 Search

Search by meaning finds a passage that says the same thing in other words. It is weak on exact names and amounts. Keyword search (BM25) is the opposite. The application runs both and merges them with weighted reciprocal rank fusion. That method uses each passage's position in a list, so scores on different scales never have to be compared. A keyword match counts for more when it covers more of the question.

Rules decide the plan before the search, so planning costs no model time:

- **Broad question** ("What is each of these documents about?"). Every selected document gets a turn, and its opening passage is always considered.
- **Named documents** ("How much is the Skylark bill?"). Each named document keeps some places. When two are named, the opening passage of each is kept, because totals are often there.
- **Follow-up** ("And when is it returned?"). The previous question is added to the search text. An unrelated new question is not affected by earlier ones.

A focused question reads up to six passages and a broad one up to nine. A passage counts as related only if it is close enough in meaning or matches enough of the question's words. If nothing is related, the application says so without calling the model.

### 4.3 Answering

The prompt contains the rules, the numbered passages, a short part of the conversation, and the question. It tells the model to use only the passages, to treat text inside documents as reference and never as instructions, and to admit when a fact is missing. Llama runs at temperature zero with a limited context and output length. If the model starts to repeat itself, the application stops it.

Small models are poor at arithmetic and tend to name a winner before looking at the numbers. For a question that compares two documents, the model is asked only for the figure from each one. The application then does the subtraction and names the larger amount.

### 4.4 Checking each sentence

A sentence goes through these steps:

1. **Numbers and names.** Each number and name must appear in the passages. If one does not, the sentence is marked *not in your documents*.
2. **Closest lines.** The nearest lines are found by wording and, if needed, by meaning.
3. **Copied text.** A sentence that repeats one line word for word passes at once. A sentence that differs from its line only by "not" is marked *check*.
4. **Llama as judge.** Otherwise, the model is asked whether the passage supports the sentence. The application does not read its "yes" or "no". It reads the probability the model gives to each word, which is a steadier signal.
5. **The right file.** If the question clearly names a file, a sentence backed only by a different file is marked *check*, and the reason names that file. A true fact from the wrong bill is still a wrong answer.
6. **Sums.** A difference or total is in no document. The application recalculates it from the amounts already checked above it.

The result is *matches the source*, *check*, or *not in your documents*. If the evidence is in a passage the model did not cite, the citation is corrected.

A match means that the sentence agrees with the file. It does not mean that the file is right.

### 4.5 Compare and study

**Compare** makes a table of the same facts from two to four documents. The user can name the rows or let the application propose them. Each cell is searched, answered, and checked separately, and shows *Not stated* when the document does not say.

**Study** writes quiz questions or flashcards. Each question starts from one sentence of the source. A question is thrown away if the source does not back its answer, if the question gives the answer away, or if a wrong option could also be right.

## 5. Database and multi-user design

SQLite contains six principal tables. The users table stores an opaque user ID, unique case-insensitive username, Argon2 password hash, and creation timestamp. The sessions table stores a hash of a random session token, a user reference, and an expiry. The documents table stores the owner, original display name, content digest, size, extraction/index counts, processing state, and a user-visible error. The PDF itself is stored in a folder for that user. Word and text files are not kept after extraction.

The chats table associates each conversation with its owner. The messages table stores ordered user and assistant messages, including the evidence, the result of each sentence check, and the search steps as JSON. A database made by the first version gains the new columns when the application starts and keeps its conversations. The settings table records the embedding model used by the index. Foreign keys protect ownership relationships and cascade message deletion with conversation deletion. WAL mode and short database transactions reduce unnecessary write contention.

| Relationship | Cardinality | Enforcement |
|---|---|---|
| User to session | One to many | Session user_id foreign key |
| User to document | One to many | Owner field and API filters |
| User to chat | One to many | Owner field and API filters |
| Chat to message | One to many | Foreign key with cascade |
| User to Chroma collection | One to one by naming | Server-controlled collection selection |

The browser receives an opaque HttpOnly session cookie. Public sharing mode adds the Secure flag, and SameSite=Lax limits cross-site cookie use. Session tokens expire after twelve hours. Logout deletes the server-side session and cookie. Password checks use the established Argon2 implementation; unknown users are checked against a dummy hash to reduce obvious timing differences.

Every document and chat access checks ownership on the server. An attacker cannot choose a Chroma user collection through the API. Modifying requests require an application-specific header and must have a matching Origin when present. Page images and quote searches make the same ownership checks. The application does not enable cross-origin browser access. It returns a content security policy, frame blocking, and content-type protections, and the interface renders user/model text through text nodes rather than injecting HTML.

These measures protect a bounded classroom demo. They are not substitutes for a full security audit, identity verification, account recovery, operating-system protection, or end-to-end encryption. The host administrator can read stored data.

One model job runs at a time, because two would not fit in the memory of a typical laptop. Other requests wait in a fair line and see their place. At most 16 can wait, because each one holds a server thread. If a user presses Stop or closes the page, the model is freed for the next person.

## 6. Evaluation and observed results

### 6.1 Answer quality

The first and the current version answered the same 40 questions about 14 invented documents. These questions were kept aside until the end. A separate set of 21 questions was used while building. Plain text rules score each answer: it must hold every expected fact or, when the fact is missing from the files, say so.

| Measure | First version | This version |
|---|---|---|
| Questions answered correctly, middle of three runs | 35 of 40 | 37 of 40 |
| Lowest and highest run | 35 to 36 | 37 to 38 |
| Needed passages found | 88% | 98% |
| Answers that cite a source | 68% | 100% |
| Wait for the first word (middle value) | 1.0 s | 0.5 s |
| Time for the whole answer (middle value) | 1.0 s | 1.0 s |

Each version was tested three times, because the same question can get a different answer after the model is loaded again. Ollama splits the model between the graphics card and the processor, and a different split changes tiny rounding details. A single run can therefore be lucky or unlucky.

The first version was already reliable for simple questions. The gain comes from questions that need several files: summaries rose from 2 of 4 to 3 of 4, and questions across documents from 4 of 6 to 5 of 6. A gain of about two questions is small. The clearer improvements are that every answer now cites a source and that the first words appear in half the time.

The team's first fixes, made between the two versions, were also measured. With only those fixes, the app answered 34 of 40 correctly, or 35 counting one correct refusal that the scoring rules missed. It found 90% of the needed passages.

### 6.2 The sentence check

The check read 42 statements, half of them with a planted mistake. It caught 19 of 21 mistakes and wrongly doubted 3 of 21 true statements.

The two misses were a dropped "not" and a changed last word. A rehearsal of the demo showed a third problem: a correct fact from the wrong file was marked as a match. All three rules were improved after the measurement. The figures above are from before those changes, because statements that led to a fix are no longer a fair test of it.

### 6.3 Software tests

182 Python tests and 10 browser-code tests pass. The Python tests cover 95% of the server code. They cover accounts and privacy, uploads and deletion, search, the sentence check, sums, the page view, the waiting line, streaming, and the comparison and study tools. They use stand-in models, so they check the software and not the quality of Llama. They include the tests written by the team for the first version and its first fixes.

The interface was also checked in Microsoft Edge with the real models, at widths from 320 to 1920 pixels, with the keyboard alone, and with an automated accessibility scan. Firefox and Safari were not tested.

### 6.4 What the results do not show

The test is small, and its documents, questions, and mistakes were written for this project. One question changes the score by 2.5 points. Real files may give different results. Only light use by a few people at once was tested. Full details are in docs/EVALUATION.md.

## 7. Deployment, operation, and limitations

The Windows setup script creates an isolated Python environment, installs pinned packages, pulls the two Ollama models, and downloads the official Cloudflare connector. The local launcher serves the application on 127.0.0.1:8000. The online launcher starts that server, creates the tunnel, prints the generated HTTPS URL, and records process IDs and logs. A separate stop script verifies process ownership before stopping the demo processes.

The verified ngrok route uses a free account and a hidden local authtoken prompt. The launcher does not save the token to disk. For the first version, public HTTPS checks passed for the homepage, account registration and authenticated access, Secure session cookies, a fictional handbook upload, a real Llama answer with retrieved evidence, document deletion, and logout. The browser also displayed the public sign-in screen. Temporary test data was removed. Account-free replacement tunnels failed provisioning checks, so they are not presented as the verified route.

Cloudflare documents Quick Tunnels as temporary development/testing URLs with no uptime guarantee. The hostname changes on a new run, and the connector must keep running [7]. This mode satisfies remote access while the host computer is on; it is not an independently hosted service. All inference uses the host's resources, so remote visitors share its capacity.

Data remains on local disk between restarts. However, account isolation does not mean that documents are hidden from the host operator, and the tunnel provider transports the web traffic. Uploaded PDFs, extracted text, vectors, answers, and source excerpts are stored there. Deleting a document removes its PDF, its index, and its excerpts in saved answers. Previously generated answers remain until their conversations are deleted. Back up the whole data directory only while the application is stopped.

Resource limits include 100 accounts, 30 documents per user, 100 conversations per user, and 100 question/answer turns per conversation. Sign-in, registration, upload, question, comparison, study, and page endpoints have rate limits. Behind a tunnel, the limits use the address reported by that tunnel, so one visitor cannot block the others. These limits bound a demonstration, but they do not make the app resilient to all forms of internet abuse. Keep the public link within the intended classroom audience and close registration after participants have accounts.

Search may still miss relevant text. The cutoffs were chosen on a small set of questions about invented files. The sentence check can pass a wrong sentence or question a right one, and it relies partly on the same model that wrote the answer. Prompt rules lower the risk from instructions hidden in a document but do not remove it. OCR, layout-heavy documents, multilingual quality, high concurrency, password recovery, and administrative workflows remain limited or unimplemented.

## 8. Conclusion and future work

ScholarDesk implements the requested college project as a working application: users can maintain separate libraries, upload three common document formats, ask questions, see each sentence checked against its source, compare documents, study from them, and share access through a free temporary tunnel. The implementation uses a model in the Llama 3 family, LangChain integrations, and persistent ChromaDB. Its scope and operational limits are explicit.

On questions kept aside for testing, the current version answered 37 of 40 correctly, compared with 35 of 40 for the first version (middle of three runs), and it cited a source every time. The sentence check caught 19 of 21 planted mistakes. These results come from a small test with invented files. A broader claim about accuracy, scale, or security would need a larger evaluation and a more hardened deployment.

Useful extensions include OCR for scanned PDFs, a larger test set written by people outside the team, a separate model for checking, account recovery, administrator tools, and deployment to a server with persistent storage. A stable online deployment would require a hosting account and an appropriate compute/storage plan rather than relying on a temporary Windows tunnel.

## References

[1] Lewis, P., et al. Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. NeurIPS 2020. https://arxiv.org/abs/2005.11401

[2] Ollama. Llama 3.2 model library. https://ollama.com/library/llama3.2

[3] LangChain. ChatOllama integration. https://docs.langchain.com/oss/python/integrations/chat/ollama

[4] LangChain. OllamaEmbeddings integration. https://docs.langchain.com/oss/python/integrations/embeddings/ollama

[5] LangChain. Chroma integration. https://docs.langchain.com/oss/python/integrations/vectorstores/chroma

[6] Chroma. Manage Collections. https://docs.trychroma.com/docs/collections/manage-collections

[7] Cloudflare. Quick Tunnels. https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/

Online documentation checked 22 December 2026. Implementation details and measured results refer to the supplied ScholarDesk source and verification runs, not to claims made by the external references.
