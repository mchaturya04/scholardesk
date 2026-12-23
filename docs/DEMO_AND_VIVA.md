# Presentation walkthrough and viva notes

## Five-minute demonstration

1. Explain the problem: the model does not automatically know your documents. Retrieval adds relevant source text at question time.
2. Open the shared HTTPS link and create an account. Explain that each account has a separate Chroma collection and server-side ownership checks.
3. Upload the fictional sample TXT, Word, and PDF. Explain extraction, chunking, embedding, and persistent indexing.
4. Ask the library closing-time question. Open a source card and point to the supporting sentence.
5. Select the PDF, ask the final-project weighting question, and show the PDF page reference.
6. Ask the scholarship award-amount question. Explain why acknowledging a missing fact is preferable to inventing one.
7. Open a second account in a private browser window and show its empty library.
8. Finish with the architecture, the automated tests, and the limitations: one local inference task at a time, temporary link, no OCR, and no guarantee of model correctness.

## Questions you should be able to answer

**What is RAG?** A workflow that retrieves relevant external evidence and supplies it to a language model before it generates an answer.

**Did you train Llama?** No. This application performs inference-time retrieval and prompting using an existing model. Uploading a document adds it to an index; it does not modify Llama's model weights.

**What is an embedding?** A numerical representation of text used to compare semantic similarity. The same embedding model must encode documents and questions.

**Why ChromaDB?** It persists document vectors and metadata and supports similarity retrieval. Separate collections and server-side selection keep account retrieval separate.

**Why use overlapping chunks?** Small passages fit the model's context, while overlap can preserve context across boundaries. Too much overlap wastes space and can return repetitive evidence.

**How does LangChain contribute?** The project uses its recursive splitter, document/message structures, Ollama chat and embedding integrations, and Chroma integration.

**How do you prevent cross-user access?** The server derives the user from an authenticated session, checks document/chat ownership in SQLite, and selects that user's Chroma collection. Hiding files in the browser alone would be insufficient.

**Can citations be wrong?** Yes. The app displays real retrieved excerpts and removes out-of-range numeric references, but it does not prove that every generated claim follows from its cited passage.

**Is a cosine score a confidence percentage?** No. The configured distance cutoff is a retrieval heuristic. It must be evaluated and tuned on representative questions.

**Is the application fully offline?** Local preview can operate after installation and model downloads without a paid API. Public sharing requires the host's internet connection and Cloudflare Tunnel.

**Is this cloud hosting?** No. The requested free shared-demo mode exposes the application running on a Windows host. Visitors use a public HTTPS link, but the host must remain on.

**What would you improve next?** OCR, a background ingestion queue, query rewriting and reranking, a larger evaluation dataset, citation entailment checks, account recovery, and independent hosting with persistent storage.

## Before presenting

Start Ollama, start online sharing, confirm the current URL on another device, create your own account, and upload the sample documents in advance. Keep the computer awake and use non-sensitive documents. Keep a local preview available if the presentation network blocks tunnels. Explain any test result accurately rather than claiming a broad accuracy percentage that was not measured.
