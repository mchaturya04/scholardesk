# How ScholarDesk was tested

Recorded 23 December 2026. Computer: Windows laptop, NVIDIA RTX 3050 Ti (4 GB), Python 3.12.16. Models: `llama3.2:3b` and `nomic-embed-text` through Ollama 0.40.25.

## Summary

| Measured on questions kept aside until the end | First version | This version |
|---|---|---|
| Questions answered correctly, middle of three runs | 35 of 40 | **37 of 40** |
| Lowest and highest run | 35 to 36 | **37 to 38** |
| Needed passages found | 88% | **98%** |
| Answers that cite a source | 68% | **100%** |
| Wait for the first word (middle value) | 1.0 s | **0.5 s** |
| Time for the whole answer (middle value) | 1.0 s | 1.0 s |

The sentence check is new, so there is nothing to compare it with. It caught 19 of 21 planted mistakes and wrongly doubted 3 of 21 true statements.

The gain in correct answers is about two questions, which is small for a test of 40. The larger difference is that every answer now cites its source, and a reader can see which sentences to check.

## Answer quality

Run it yourself:

```powershell
.\.venv\Scripts\python.exe -m evals.run answers --set test --repeat 3 --save
```

This takes several minutes. Use `search` or `errors` instead of `answers` for the other parts. Saving one part keeps the saved results of the others.

### Method

- **Library.** 14 invented documents, 88 passages. They include near-duplicates, such as two bills with the same layout, so that search has something to confuse.
- **Two sets of questions.** 21 tuning questions were used while building. The 40 test questions were kept aside and used for the numbers above.
- **Seven kinds:** exact names, single facts, reworded, follow-up, across documents, summaries, and questions whose answer is not in the files.
- **Scoring.** Plain text rules, with no AI. An answer is correct if it holds every expected fact. For a missing fact, it is correct if the app says so. A right answer in unexpected words counts as wrong.
- **Three runs.** The same question can get a different answer after the model is loaded again. On this computer, Ollama splits the model between the graphics card and the processor, and a different split changes tiny rounding details in the calculation. Each version was therefore tested with three splits: Ollama's own choice, everything on the graphics card, and about half. The tables show the middle run. Speed comes from Ollama's own choice.
- **First version.** `evals/original.py` keeps the first version's search and prompt, from before the fixes in `docs/CHANGES.md`. Both versions use the same models and files.

### Correct answers by kind

| Kind | Questions | First version | This version |
|---|---|---|---|
| Exact names and codes | 6 | 100% | 100% |
| Single facts | 8 | 88% | 88% |
| Follow-up questions | 4 | 100% | 100% |
| Reworded questions | 6 | 100% | 100% |
| Questions across documents | 6 | 67% | 83% |
| Summaries of several files | 4 | 50% | 75% |
| Answer not in the files | 6 | 100% | 100% |

The first version was already good at simple questions. The gain is in questions that need several files.

### After the first fixes

The fixes in `docs/CHANGES.md` came between the two versions, and one of them changes the search. The app with only those fixes was measured in the same way, three times:

- **Correct answers:** 34 of 40 in every run. One of the six wrong answers was a correct refusal in words that the scoring rules did not recognise, so 35 is fairer.
- **Needed passages found:** 90%.
- **Answers that cite a source:** 71%.

These numbers are not on the Quality page.

### The wrong answers

1. "When is the computing laboratory open?" The answer gave the opening time but not the closing time.
2. "Which documents mention Dr. Helena Marsh, and what is the role in each?" The answer named one role and missed another document.
3. "What are the most important rules in these documents?" In two of the three runs, the answer described the files instead of giving their rules.

The first two were wrong in every run.

## The sentence check

The check was given 42 statements about the test library: 21 true, and 21 with a planted mistake.

| Kind of mistake | Caught |
|---|---|
| Invented fact | 2 of 2 |
| Wrong name | 2 of 2 |
| Wrong number | 3 of 3 |
| Says the opposite | 4 of 5 |
| Facts mixed up | 8 of 9 |

### What changed after this measurement

The two missed mistakes showed two weak rules, and a rehearsal of the demo showed a third. All three were fixed afterwards:

1. **A dropped "not".** The file says residents *may not* move furniture, and "residents may move furniture" was marked green. Now a sentence that differs from its line only by "not" is never green.
2. **A changed last word.** A sentence copied from a line could end in a different word and still pass. Now only a unit after a number may be extra.
3. **The right fact from the wrong file.** Asked for the late fee on the Skylark phone bill, which has none, the app gave the fee from the Riverlight power bill and marked it green. Now the sentence is marked *check*, and the reason names the other file.

The table above and the Quality page show the result **before** these fixes. The test statements are no longer unseen for rules 1 and 2, so a new score on them would look better than it should.

## Automated tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
node --test "tests/js/*.test.js"
```

182 Python tests and 10 browser-code tests pass. The Python tests cover 95% of the server code. They need no model, so they give the same result every time.

| Area | What is tested |
|---|---|
| Accounts and privacy | Sign-in, sessions, visitor addresses behind a tunnel, and one user trying to reach another user's files, pages, and chats |
| Documents | File types, broken files, duplicates, deletion, restart during an upload |
| Search | Keyword ranking, merging, named files, follow-ups, broad questions |
| Sentence check | Wrong numbers and names, dropped "not", mixed-up facts, wrong file, repaired citations |
| Sums | Differences, totals, and which amount is larger |
| Page view | Finding a quote on a PDF page, missing pages, size limits |
| Waiting line | Order, time limit, a full line, and freeing the model after Stop or a closed page |
| Answers from start to finish | Real search and storage with stand-in models |
| Compare and Study | Missing facts, unsupported cards, wrong options |
| Browser code | Answer formatting without running any HTML from a file |

They include the team's earlier tests. The nine from the first version still pass, and one of them now uses a shorter wait. Of the tests added with `docs/CHANGES.md`, one was replaced, because documents no longer need to be uploaded again.

## Checks in a real browser

Done in Microsoft Edge with the real models: adding and deleting files, a broken PDF, asking, follow-ups, Stop, export, comparing, quiz and flashcards, signing out in the middle of an answer, and using the app with only the keyboard. Every page was checked at widths from 320 to 1920 pixels. The axe accessibility scan found no problems on the pages it covered. Firefox and Safari were not tested.

## Limits of these results

- The test is small. One question more or less changes the score by 2.5 points.
- The documents, questions, and planted mistakes were written for this project, not by outside people. Real files may give different results.
- A green sentence matches the file. That does not make the file right.
- Speed depends on the computer and on how many people are using it. Only light use by a few people at once was tested.
- No outside security test was done.

## Public sharing

The first version was checked over a public ngrok link on 22 December 2026: sign-up, a secure cookie, an upload, a real answer, deletion, and sign-out. **This version has only been run on a local computer.** Before the presentation, start sharing and go through this list on another device:

1. Open the link and create two accounts. Each must see only its own files.
2. Add the sample files, ask a question, and open a citation.
3. Check that the answer appears word by word through the tunnel.
4. Ask from both accounts at once. The second must see its place in line.
5. Restart sharing, sign in again, and check that the files are still there.
