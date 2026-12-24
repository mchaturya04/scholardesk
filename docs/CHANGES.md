# Demo reliability fixes

> Draft, 23 December 2026. Team: check this against the code and rewrite it in your own words before submitting.

These five problems were found in a code review done with Claude Code, which also drafted the fixes and this document. The rate-limit and citation problems were reproduced by running that code on its own. The others were found by reading the code and, for the embedding prefixes, the model's documentation.

## What changed later

These fixes are still in the app, some in another form:

- **Fixes 1 and 4** work as described. The waiting line is now in `app/jobs.py`, keeps the order of arrival, and shows each person their place. A question can wait up to two minutes. The limit of 16 waiting requests is unchanged.
- **Fix 2** is now in `app/embeddings.py`. Documents no longer need to be uploaded again: the app rebuilds their vectors the first time they are used, and documents that were marked failed for this reason come back by themselves.
- **Fix 3** is now `tidy_answer` in `app/grounding.py`. The app also checks whether a passage supports each sentence.
- **Fix 5** is no longer needed. The app can now summarize several files.

## Fixes to the second version

Found by testing the second version against a running server. Claude Code found these and drafted the fixes.

- **Stop froze the AI for everyone.** When someone pressed Stop or closed the tab, the app kept the model, or that person's place in line. Everyone after them waited and then got an error. The response now always gives both back (`app/streaming.py`).
- **Facts with "not" were treated as missing.** "The rent does not include electricity" was labelled as not in the documents, and Compare showed "Not stated", even when a file says exactly that. Such a sentence is now checked when a line in the file covers it (`app/grounding.py`).
- **Some narrow questions were answered like summaries.** "What is the difference between mitosis and meiosis?" gave every file a place and left little room for the right one. Comparing topics is now separate from comparing files (`app/retrieval.py`). None of the 61 evaluation questions changes category.

The measured results in `EVALUATION.md` are from before these three fixes.

## 1. Visitors over ngrok shared one rate limit

- **Problem:** the app recognised only Cloudflare's visitor-address header. Over ngrok every visitor looked like `127.0.0.1`, so the limit of 5 registrations per hour applied to everyone together. In a simulation of 8 visitors, the 6th was refused.
- **Fix:** each launcher sets `CLIENT_IP_HEADER` to the header its tunnel uses. ngrok adds the real address after anything the visitor sent, so only the last value is trusted.
- **Also changed:** classmates on one campus network can share an address, so the per-address limits rose from 5 to 60 registrations per hour and from 12 to 60 logins per 5 minutes. The limit of 20 logins per username per 5 minutes is unchanged.
- **Code:** `client_key` in `app/security.py`, the limits in `app/main.py`, and the three `Start-*.ps1` launchers.

## 2. Embeddings were missing their task prefixes

- **Problem:** `nomic-embed-text` expects `search_document: ` before passages and `search_query: ` before questions. Neither Ollama nor LangChain adds them.
- **Fix:** `NomicEmbeddings` in `app/rag.py` adds the right prefix. Other embedding models are unaffected.
- **Consequence:** old and new vectors are not comparable. On the first start after upgrading, ready documents are marked failed and must be deleted and uploaded again. Accounts and chats are kept.
- **Not measured:** how much this improves retrieval.

## 3. Grouped citations were not handled

- **Problem:** only `[1]` was recognised. `[1, 2]` was not clickable, and an invented source in `[1, 9]` was not removed.
- **Fix:** `clean_citations` in `app/rag.py` turns `[1, 2]` into `[1][2]` and drops numbers that were not retrieved. It does not check that a passage supports the claim.

## 4. Requests failed immediately while the model was busy

- **Problem:** one model job runs at a time, and any other request got an error at once.
- **Fix:** requests wait up to 45 seconds for a turn (`model_job` in `app/main.py`). At most 16 can wait, because each one holds a server thread.
- **Trade-off:** jobs still run one at a time, and waiting requests are not guaranteed to run in arrival order.

## 5. The first suggested question did not suit the app

- **Problem:** "Summarize the key ideas in my documents" needs whole documents, but the model receives at most five passages.
- **Fix:** it now asks about dates and deadlines, which can be answered from a few passages.

## Testing

All 21 automated test cases passed on Python 3.12 with the locked dependencies: 9 existing and 12 new. The new ones fail on the previous version. The existing busy-model test was changed to use a short wait. Problem 5 is a wording change with no test.

These tests do not use the real Llama or embedding models, a live tunnel, or a browser.

## For the team to complete

- [ ] Run a full demo over ngrok with several people on different devices, and record what happened.
- [ ] Ask the same questions with the old and new embeddings, and record how often the right passage is in the top five.
