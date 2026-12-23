# Verification record

Recorded 22 December 2026 on Windows with Python 3.12.16 and approximately 16 GB physical RAM.

## Automated suite

Command: `python -m pytest tests -vv -o faulthandler_timeout=20`

Result: **9 passed in 4.36 seconds** in the first successful run, and **9 passed in 4.19 seconds** after adding proxy chunked-request regression checks. The successful test runs required the execution environment to allow local thread/IPC behavior; an earlier restricted sandbox run stalled and was stopped. No application code was changed to weaken security or to bypass a failed assertion.

| Test | Coverage | Result |
|---|---|---|
| Auth/session/logout | Anonymous denial, cookie flags, logout, incorrect password, case-insensitive login | Passed |
| Two-user isolation | Foreign document and chat access, IDs supplied by another account | Passed |
| File validation/deletion | Unsupported/empty/binary inputs, duplicates, source cleanup, chat removal | Passed |
| Failed indexing | Error state, deletion, retry after engine recovery | Passed |
| Origin/header protection | Foreign Origin, missing app header, security headers | Passed |
| Busy and blank input | Serialized model operation, invalid question | Passed |
| Word/PDF extraction | DOCX tables and unreadable blank PDF rejection | Passed |
| Persistence/restart | SQLite records and interrupted indexing state | Passed |
| Real Chroma | Separate collections, metadata filtering, persisted records, deletion, invalid citation removal | Passed |

API tests use a deterministic injected engine. The Chroma test uses actual persistent Chroma with deterministic embeddings and a stub generator. Neither is a model quality benchmark.

## Live Ollama checks

Chat model: `llama3.2:3b`. Embedding model: `nomic-embed-text`. Actual LangChain and persistent Chroma integrations were used.

| Check | Result |
|---|---|
| TXT handbook upload | 2 chunks; 1.64 s |
| DOCX policy upload | 1 chunk; 0.13 s |
| Two-page PDF upload | 2 chunks; 0.19 s |
| Library weekday closing time | Answered 8 PM with citation; 10.62 s |
| Scholarship amount absent from files | Responded: “I cannot find the answer in the selected documents.” |
| DOCX selected, retention question | Answered 30 days |
| PDF selected, assessment weighting | Answered 40%; retrieved source page 1 |

These are single runs against small fictional documents. No statistically meaningful latency, recall, precision, faithfulness, or load metric was measured.

## Browser coverage

Account creation, private workspace rendering, submitting a real-model question, showing the saved answer, and opening its cited source excerpt were verified in the in-app browser. The upload file-picker automation stalled before selecting a file; uploads were separately verified through the HTTP API, and the browser chat check used a prepared fictional sample fixture. Narrow and desktop layout checks were attempted; the browser's resized screenshot capture was partially clipped by the test surface, so no claim of complete cross-browser visual coverage is made.

## Manual acceptance checks for submission

1. Open the shared HTTPS link from a separate device.
2. Create two accounts and verify that each sees only its own content.
3. Upload each sample through the browser's file picker.
4. Ask a supported question and click its citation.
5. Select only the PDF and verify the page-1 evidence.
6. Ask an unsupported question and inspect the response.
7. Reopen and export a conversation.
8. Delete one document; confirm its source excerpts disappear, while saved answers remain until their chat is deleted.
9. Restart sharing; sign in again and confirm data persists.

## Practical limitations

One model task at a time, heuristic retrieval threshold, no OCR, no legacy DOC parser, no account recovery, no production penetration test, and no guarantee against hallucinations or document prompt injection. Cloudflare's temporary hostname and the host's network availability must be checked before the presentation.

## Public HTTPS verification

The initial Cloudflare endpoint served the homepage and accepted a secure-cookie registration, but logout exposed the chunked-request bug described above. That bug was fixed and the nine tests passed again. Subsequent account-free endpoints failed DNS/public-access checks; a second provider also failed TLS validation. Certificate verification was not disabled. Those endpoints are not presented as working deployment links.

The free ngrok account was connected using the official client. `Start-Ngrok.ps1` and a double-click launcher provide a hidden local token prompt with no token storage by the launcher. After the user entered the credential locally, the assigned public HTTPS endpoint passed the following checks:

| Public check | Observed result |
|---|---|
| Homepage | HTTP 200 and ScholarDesk content |
| Temporary account registration and authenticated access | Passed |
| Session cookie | Secure flag present |
| Fictional handbook upload | HTTP 201 |
| Real Llama question and retrieved sources | HTTP 200; answer included the expected 8 PM fact and sources |
| Temporary document deletion | HTTP 200 |
| Logout and subsequent authenticated-route denial | HTTP 200, then HTTP 401 |
| Browser interface | Public sign-in screen displayed after ngrok's free-plan Visit Site page |

The temporary verification account and its document were removed. These checks establish the observed public demonstration flow, not independent uptime, a security audit, or high-concurrency performance. The host computer, application, Ollama, tunnel process, and internet connection must remain available.
