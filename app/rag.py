"""The answer pipeline: private hybrid retrieval, local Llama generation, and an evidence check."""
import json
import logging
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
import chromadb
import httpx
from chromadb.config import Settings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama, OllamaEmbeddings
from .config import (BROAD_PASSAGES, CHAT_MODEL, DATA, EMBED_MODEL, FOCUSED_PASSAGES, KEEP_ALIVE, MAX_WAITING, OLLAMA_URL)
from .embeddings import TaskEmbeddings
from .extraction import chunks_for, extract  # noqa: F401  (part of this module's public API)
from .grounding import annotate, is_repeating, tidy_answer
from .jobs import ModelLine
from .prompts import ANSWER_RULES, NOT_FOUND, question_prompt
from .retrieval import Candidate, KeywordIndex, Passage, QuestionPlan, choose, fuse, plan_question
from .sums import settle
from .verifier import Verifier

logger = logging.getLogger('scholardesk')
model_line = ModelLine(MAX_WAITING)
model_lock = model_line.lock

POOL = 24
PER_DOCUMENT_POOL = 4
TRACE_ROWS = 12
EMBED_BATCH = 24
# A passage must be this similar in meaning, or match this share of the question's words, to count as related.
# Both values were chosen on the tuning questions. Off-topic questions scored below them.
MIN_SIMILARITY = 0.55
MIN_KEYWORD_SHARE = 0.25
# Bump when stored vectors must be rebuilt. Older passages are re-embedded the next time they are used.
INDEX_FORMAT = 2


@dataclass(frozen=True)
class Evidence:
    plan: QuestionPlan
    sources: list[dict]
    trace: dict


def _elapsed(since: float) -> int:
    return round((time.perf_counter() - since) * 1000)


def _document_filter(document_ids: list[str]) -> dict:
    return {'document_id': document_ids[0]} if len(document_ids) == 1 else {'document_id': {'$in': document_ids}}


class Engine:
    judge = None

    def __init__(self):
        self.client = chromadb.PersistentClient(path=str(DATA / 'chroma'), settings=Settings(anonymized_telemetry=False))
        self.embeddings = TaskEmbeddings(OllamaEmbeddings(model=EMBED_MODEL, base_url=OLLAMA_URL, keep_alive=_seconds(KEEP_ALIVE),
                                                          client_kwargs={'timeout': 180}), EMBED_MODEL)
        self.model = self.chat_model(num_predict=650)
        self.judge = Verifier()

    @staticmethod
    def chat_model(**options) -> ChatOllama:
        return ChatOllama(model=CHAT_MODEL, base_url=OLLAMA_URL, temperature=0, num_ctx=4096, keep_alive=KEEP_ALIVE,
                          client_kwargs={'timeout': 180}, **options)

    @cached_property
    def _indexes(self) -> dict[str, KeywordIndex]:
        return {}

    def warm_up(self) -> None:
        """Load both models before the first question, so nobody waits for a cold start."""
        self.embeddings.embed_query('hello')
        self.chat_model(num_predict=1).invoke('hello')

    def store(self, user_id: str) -> Chroma:
        return Chroma(collection_name='user_' + user_id.replace('-', ''), client=self.client,
                      embedding_function=self.embeddings, collection_metadata={'hnsw:space': 'cosine'})

    def add(self, user_id: str, chunks: list[Document], document_id: str) -> None:
        store = self.store(user_id)
        self._indexes.pop(user_id, None)
        marked = [Document(page_content=c.page_content, metadata={**c.metadata, 'format': INDEX_FORMAT}) for c in chunks]
        # Batch embeddings to cap memory use and request size.
        try:
            for offset in range(0, len(marked), EMBED_BATCH):
                batch = marked[offset:offset + EMBED_BATCH]
                store.add_documents(batch, ids=[f'{document_id}_{offset + i}' for i in range(len(batch))])
        except Exception:
            store._collection.delete(where={'document_id': document_id})
            raise

    def delete(self, user_id: str, document_id: str) -> None:
        self._indexes.pop(user_id, None)
        self.store(user_id)._collection.delete(where={'document_id': document_id})

    def index(self, user_id: str) -> KeywordIndex:
        """Return the keyword index for this user, and refresh vectors stored by an older version."""
        if user_id not in self._indexes:
            collection = self.store(user_id)._collection
            stored = collection.get(include=['documents', 'metadatas'])
            rows = list(zip(stored['ids'], stored['documents'], stored['metadatas']))
            self._refresh(collection, [row for row in rows if row[2].get('format') != INDEX_FORMAT])
            self._indexes[user_id] = KeywordIndex([_passage(*row) for row in rows])
        return self._indexes[user_id]

    def _refresh(self, collection: chromadb.Collection, rows: list[tuple[str, str, dict]]) -> None:
        for offset in range(0, len(rows), EMBED_BATCH):
            batch = rows[offset:offset + EMBED_BATCH]
            collection.update(ids=[key for key, _, _ in batch],
                              embeddings=self.embeddings.embed_documents([text for _, text, _ in batch]),
                              metadatas=[{**metadata, 'format': INDEX_FORMAT} for _, _, metadata in batch])

    def _vector_search(self, user_id: str, vector: list[float], document_ids: list[str], limit: int) -> list[tuple[Passage, float]]:
        found = self.store(user_id)._collection.query(query_embeddings=[vector], n_results=limit, where=_document_filter(document_ids),
                                                      include=['documents', 'metadatas', 'distances'])
        rows = zip(found['ids'][0], found['documents'][0], found['metadatas'][0], found['distances'][0])
        return [(_passage(key, text, metadata), 1 - distance) for key, text, metadata, distance in rows]

    def _candidates(self, user_id: str, plan: QuestionPlan, document_ids: list[str]) -> list[Candidate]:
        index = self.index(user_id)
        vector = self.embeddings.embed_query(plan.search_text)
        by_meaning = self._vector_search(user_id, vector, document_ids, POOL)
        by_keyword = index.search(plan.search_text, set(document_ids), POOL)
        seen = {p.document_id for p, _ in [*by_meaning, *by_keyword]}
        wanted = [d for d in (document_ids if plan.broad else plan.mentioned) if d in document_ids and d not in seen]
        extra = [hit for d in wanted for hit in self._vector_search(user_id, vector, [d], PER_DOCUMENT_POOL)]
        opened = document_ids if plan.broad else plan.mentioned if len(plan.mentioned) > 1 else ()
        openings = [p for p in index.passages if p.chunk == 1 and p.document_id in opened]
        return _combine(by_meaning, by_keyword, extra, openings)

    def search(self, user_id: str, question: str, document_ids: list[str], history: list[dict]) -> Evidence:
        started = time.perf_counter()
        index = self.index(user_id)
        names = {p.document_id: p.name for p in index.passages if p.document_id in document_ids}
        plan = plan_question(question, history, names)
        candidates = self._candidates(user_id, plan, document_ids)
        chosen = choose(_related(candidates, plan), plan, BROAD_PASSAGES if plan.broad else FOCUSED_PASSAGES)
        if plan.broad:
            chosen = sorted(chosen, key=lambda c: (c.passage.name, c.passage.chunk))
        sources = [{'number': n, 'document_id': c.passage.document_id, 'name': c.passage.name, 'page': c.passage.page,
                    'chunk': c.passage.chunk, 'text': c.passage.text} for n, c in enumerate(chosen, 1)]
        library = {'documents': len(names), 'passages': sum(p.document_id in names for p in index.passages)}
        return Evidence(plan, sources, _trace(plan, candidates, chosen, names, library, _elapsed(started)))

    def passages(self, user_id: str, document_ids: list[str]) -> list[Passage]:
        wanted = set(document_ids)
        found = [p for p in self.index(user_id).passages if p.document_id in wanted]
        return sorted(found, key=lambda p: (document_ids.index(p.document_id), p.chunk))

    def closest(self, user_id: str, text: str, document_id: str, limit: int) -> list[Passage]:
        return [p for p, _ in self._vector_search(user_id, self.embeddings.embed_query(text), [document_id], limit)]

    def structured(self, schema: dict, rules: str, text: str, length: int) -> dict:
        """Ask for JSON that must match a schema. Ollama enforces the shape while the model writes."""
        reply = self.chat_model(num_predict=length, format=schema).invoke([SystemMessage(content=rules), HumanMessage(content=text)])
        try:
            result = json.loads(str(reply.content))
        except json.JSONDecodeError:
            # The model ran out of room before closing the JSON. Callers treat an empty result as a failed draft.
            return {}
        return result if isinstance(result, dict) else {}

    def _messages(self, question: str, evidence: Evidence, history: list[dict]) -> list:
        named = sorted({s['name'] for s in evidence.sources if s['document_id'] in evidence.plan.mentioned})
        compared = tuple(named) if evidence.plan.compares and len(named) > 1 else ()
        # A comparison names its own documents. Earlier answers only distract the model from them.
        prompt = question_prompt(question, evidence.sources, [] if compared else history, evidence.plan.broad, compared)
        return [SystemMessage(content=ANSWER_RULES), HumanMessage(content=prompt)]

    def finish(self, text: str, evidence: Evidence) -> tuple[str, list[dict], list[dict]]:
        """Tidy the model output, check each sentence, and mark which sources were really used."""
        sources = evidence.sources
        answer = tidy_answer(text, {s['number'] for s in sources})
        answer = settle(answer, sources) if evidence.plan.compares else answer
        if not answer:
            raise RuntimeError('The model returned an empty answer.')
        answer, claims = annotate(answer, sources, self.embeddings.embed_documents, self.judge, evidence.plan.asked)
        return answer, [{**s, 'cited': f'[{s["number"]}]' in answer} for s in sources], claims

    def answer(self, user_id: str, question: str, document_ids: list[str], history: list[dict]) -> tuple[str, list[dict]]:
        evidence = self.search(user_id, question, document_ids, history)
        if not evidence.sources:
            return NOT_FOUND, []
        response = self.model.invoke(self._messages(question, evidence, history))
        answer, sources, _ = self.finish(str(response.content), evidence)
        return answer, sources

    def stream(self, user_id: str, question: str, document_ids: list[str], history: list[dict]) -> Iterator[dict]:
        """Yield sources first, then the answer word by word, then the checked version."""
        evidence = self.search(user_id, question, document_ids, history)
        yield {'type': 'sources', 'sources': evidence.sources, 'trace': evidence.trace}
        if not evidence.sources:
            yield {'type': 'done', 'answer': NOT_FOUND, 'sources': [], 'claims': [], 'trace': evidence.trace}
            return
        started, first, parts = time.perf_counter(), None, []
        for piece in self.model.stream(self._messages(question, evidence, history)):
            if text := str(piece.content):
                first = _elapsed(started) if first is None else first
                parts.append(text)
                yield {'type': 'token', 'text': text}
                if '\n' in text and is_repeating(''.join(parts)):
                    break
        written = _elapsed(started)
        yield {'type': 'checking'}
        checking = time.perf_counter()
        answer, sources, claims = self.finish(''.join(parts), evidence)
        times = {**evidence.trace['times'], 'first_word': first, 'writing': written, 'checking': _elapsed(checking)}
        yield {'type': 'done', 'answer': answer, 'sources': sources, 'claims': claims, 'trace': {**evidence.trace, 'times': times}}


def _seconds(duration: str) -> int:
    units = {'s': 1, 'm': 60, 'h': 3600}
    return int(duration[:-1]) * units[duration[-1]] if duration[-1:] in units else int(duration)


def _passage(key: str, text: str, metadata: dict) -> Passage:
    return Passage(key=key, document_id=metadata['document_id'], name=metadata['name'], page=metadata['page'],
                   chunk=metadata['chunk'], text=text)


def _combine(by_meaning: list, by_keyword: list, extra: list, openings: list[Passage]) -> list[Candidate]:
    meaning_rank = {p.key: rank for rank, (p, _) in enumerate(by_meaning, 1)}
    keyword_rank = {p.key: rank for rank, (p, _) in enumerate(by_keyword, 1)}
    keyword_share = {p.key: share for p, share in by_keyword}
    similarity = {p.key: score for p, score in [*by_meaning, *extra]}
    passages = {p.key: p for p in [*(p for p, _ in [*by_meaning, *by_keyword, *extra]), *openings]}
    scores = fuse([{p.key: 1.0 for p, _ in by_meaning}, {key: share ** 2 for key, share in keyword_share.items()}])
    first = fuse([{p.key: 1.0} for p in openings])
    return [Candidate(passage=p, score=scores.get(key, 0) + first.get(key, 0), similarity=similarity.get(key),
                      vector_rank=meaning_rank.get(key), keyword_rank=keyword_rank.get(key),
                      keyword_share=keyword_share.get(key, 0.0)) for key, p in passages.items()]


def _related(candidates: list[Candidate], plan: QuestionPlan) -> list[Candidate]:
    """Drop passages that share neither meaning nor a keyword with the question."""
    if plan.broad:
        return candidates
    return [c for c in candidates if (c.similarity or 0) >= MIN_SIMILARITY or c.keyword_share >= MIN_KEYWORD_SHARE
            or c.passage.document_id in plan.mentioned]


def _trace(plan: QuestionPlan, candidates: list[Candidate], chosen: list[Candidate], names: dict[str, str],
           library: dict[str, int], search_ms: int) -> dict:
    """What the 'How I found this' view shows. It holds names and ranks, never document text."""
    number = {c.passage.key: n for n, c in enumerate(chosen, 1)}
    ranked = sorted(candidates, key=lambda c: (c.passage.key not in number, -c.score))[:TRACE_ROWS]
    covered = {c.passage.document_id for c in chosen}
    return {'search_text': plan.search_text, 'used_history': plan.used_history, 'broad': plan.broad, 'library': library,
            'considered': len(candidates), 'chosen': len(chosen), 'covered': len(covered),
            'left_out': [{'document_id': d, 'name': n} for d, n in names.items() if d not in covered] if plan.broad else [],
            'times': {'search': search_ms},
            'rows': [{'document_id': c.passage.document_id, 'name': c.passage.name, 'page': c.passage.page, 'chunk': c.passage.chunk,
                      'vector_rank': c.vector_rank, 'keyword_rank': c.keyword_rank, 'number': number.get(c.passage.key),
                      'similarity': round(c.similarity, 3) if c.similarity is not None else None} for c in ranked]}


def readiness() -> dict:
    try:
        response = httpx.get(OLLAMA_URL + '/api/tags', timeout=4, trust_env=False)
        response.raise_for_status()
        names = {model['name'] for model in response.json().get('models', [])}
    except (httpx.HTTPError, ValueError, KeyError):
        return {'ready': False, 'missing': [], 'message': 'Ollama is not reachable. Start Ollama on the host computer.'}
    missing = [model for model in (CHAT_MODEL, EMBED_MODEL) if not names & {model, model + ':latest'}]
    return {'ready': not missing, 'missing': missing,
            'message': 'Local models are ready.' if not missing else 'A required model has not been downloaded.'}


def warm_up_in_background(engine: Engine) -> threading.Thread:
    """Warm up without delaying startup. Failure only means the first answer is slower."""
    def work() -> None:
        if readiness()['ready']:
            try:
                with model_line.turn(5):
                    engine.warm_up()
            except Exception:  # noqa: BLE001  (warming up is optional and must never stop the app)
                logger.warning('Model warm-up failed; the first answer may be slow.', exc_info=True)
    thread = threading.Thread(target=work, name='warm-up', daemon=True)
    thread.start()
    return thread
