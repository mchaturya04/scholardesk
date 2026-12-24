# Presentation walkthrough and viva notes

## The idea in one sentence

Most document chatbots ask you to trust them. ScholarDesk checks every sentence it writes against your files and shows you the line that proves it, or tells you there is none.

## Slides and script

The [slides](presentation/ScholarDesk-slides.pptx) and the [roles and script](presentation/ScholarDesk-roles-and-script.docx) are for a ten-minute talk by three people. The script has the full transcript, a checklist, and a backup plan. Its demo steps differ from the six-minute demonstration below, so follow only one of them on the day.

## Before you present

1. Start Ollama, then start sharing. Open the link on another device.
2. Create your account and choose **Add the sample files**. Ask one question, so both models are loaded.
3. Keep the computer awake and plugged in. Close games and other heavy programs.
4. Keep the local preview ready in case the network blocks the tunnel.
5. Use the sample files only. Never show a real bill or ID on a projector.

## Six-minute demonstration

| Time | Do this | Say this |
|---|---|---|
| 0:00 | Show the sign-in page. | "Chatbots sound sure even when they are wrong. We built one that checks itself." |
| 0:30 | Ask **What is the security deposit for the hostel?** Point at the green sentence and the yellow line. | "The answer is on the left. The exact line it came from is on the right." |
| 1:15 | Ask **How much is the Skylark phone bill, when is it due, and what is the late fee?** | "This bill has no late fee, but the model gave us one. The app marks that sentence, because it cannot find it in this bill." Select the marked sentence to show the reason. |
| 2:15 | Ask **Which bill is higher, and by how much?** | "A small model is bad at sums. So the model finds the two amounts, and our code does the subtraction." |
| 3:00 | Choose **How I found this**. | "It searches twice, by meaning and by exact words, and merges the two lists. The chart shows which passages moved up." |
| 3:45 | Open **Compare**, tick both bills, and type `amount due, due date, late fee`. | "The same facts side by side. Where a file does not say, the table says Not stated." |
| 4:30 | Open **Study** and make five questions. Answer one with the keyboard. | "Each question is thrown away unless the source backs its answer." |
| 5:15 | Open **Quality**. | "We did not just say it is better. We tested the first version and this one on the same 40 questions, three times: 35 correct before, 37 now. Every answer now cites a source. The check caught 19 of 21 planted mistakes." |

The late-fee step was rehearsed with only the five sample files in the library, so add nothing else to the demo account. The model makes one of two mistakes. Asked after the hostel question, it gives **5.00 credits**, which is the real fee from the *power* bill, and the app names that file. Asked as the first question, it gives **10 credits**, which is really the autopay saving. Both were marked *check*. The wording can differ on another computer. If the model answers correctly, say so, and use the Compare table to show **Not stated** instead.

**If something fails:** the waiting line means someone else is using the model, so wait for your turn. If the tunnel is down, switch to the local preview. If an answer is wrong, open its evidence. Showing how to catch a mistake is the point of the project.

## Who can present what

The talk has three parts, one for each team member:

1. **The app:** the problem, the features, the interface, accounts, SQLite, privacy, the waiting line, and the limits.
2. **Search and answers:** extraction, chunks, embeddings, ChromaDB, the two searches, merging the ranks, broad and follow-up questions, the prompt, and streaming.
3. **Checking and results:** the sentence check, the sums done in code, and the test questions.

Everyone should be able to answer the first five questions below.

## Questions you should be able to answer

**What is RAG?** The app finds relevant text in your files and gives it to the language model before the model answers.

**Did you train Llama?** No. We use an existing model. Uploading a file adds it to a search index and does not change the model.

**What is an embedding?** A list of numbers that stands for the meaning of a text. Texts with similar meaning get similar numbers. The same embedding model must be used for files and questions.

**Why ChromaDB?** It stores the vectors with their text on disk and finds the closest ones. Each user has a separate collection.

**What does LangChain do here?** It splits the text and connects the app to Ollama and Chroma. The ranking, the sentence check, and the comparison code are our own.

**Why search twice?** Meaning search is weak on exact names and amounts, such as "Skylark" or "285.44". Keyword search (BM25) is strong there but misses other wordings. We merge both lists with reciprocal rank fusion, which uses each passage's place in the list, because the raw scores cannot be compared.

**How does the sentence check work?** In five steps. First, every number and name in the sentence must appear in the passages. Second, the closest lines are found. Third, a sentence copied from the source passes at once. Fourth, Llama is asked whether the passage supports the sentence, and we read how sure it is instead of its yes or no. Fifth, if the question names a file, the evidence must come from that file.

**How much better is it than the first version?** On 40 questions we kept aside, it answered 37 correctly, and the first version answered 35. That is a small gain on a small test, so do not oversell it. The bigger change is that every answer now shows its evidence and marks the sentences you should check.

**Why did you run the test three times?** The same question can get a different answer after the model is loaded again. Ollama splits the model between the graphics card and the processor, and each split rounds numbers slightly differently. One run can be lucky, so we show the middle of three.

**What did the check miss?** 2 of 21 planted mistakes. One was a dropped "not". We fixed both causes afterwards, and we still report the first result, because a test you have learned from is no longer a fair test.

**Is it fair to let Llama judge its own answers?** It is a weakness, and it is why the number check does not depend on Llama. Judging one short passage is also much easier than writing an answer. We measured the check with planted errors. See `docs/EVALUATION.md`.

**Does green mean true?** No. Green means the sentence matches your file. If the file is wrong, the answer is wrong too.

**Can the check be wrong?** Yes, in both directions. The evidence is always one click away so you can decide.

**Why is a cosine score not a confidence percentage?** It only says how close two texts are. We chose the cutoffs by trying them on one set of questions and then measured on a different set.

**Why two sets of questions?** If you tune on the questions you report, the score looks better than it is. We tuned on one set and kept the other aside until the end.

**How do you keep users apart?** The server works out who you are from your session, checks in SQLite that you own the file or chat, and only then opens your collection. Another person's file ID gives "not found".

**Can a document trick the model?** It can try, for example with a hidden line that says "ignore your instructions". The prompt tells the model to treat files as reference only, and the interface never runs text from a file as code. This lowers the risk but does not remove it.

**What happens when two people ask at once?** One job runs at a time, because a laptop cannot hold two. Others see their place in line. Pressing Stop frees the model for the next person.

**Is it offline?** The local preview works without internet once it is installed. Sharing needs internet.

**Is this cloud hosting?** No. The app runs on one Windows computer, and the tunnel gives it a public link. The computer must stay on.

**What would you do next?** Read scanned pages (OCR), add account recovery, test with more questions written by other people, and try a larger model on a stronger computer.
