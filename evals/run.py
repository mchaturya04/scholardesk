"""Measure ScholarDesk on labelled questions about the fictional sample documents.

    python -m evals.run search            retrieval only, a few seconds
    python -m evals.run errors            planted-error check, a few seconds
    python -m evals.run answers           full answers with the real model, a few minutes
    python -m evals.run all --save        everything on the held-back test set, saved for the Quality page

Use --set tuning while changing the app. The test set is for reporting, not for tuning.

The same question can get a different answer after the model is loaded again, because Ollama splits the model
between graphics card and processor in a new way. --repeat 3 loads it three ways and reports the middle score.
Saving one stage keeps the saved results of the others.
"""
import argparse
import json
import os
import platform
import tempfile
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = Path(__file__).parent / 'questions'
RESULTS = Path(__file__).parent / 'results.json'
USER = 'evaluation'
# Layers on the graphics card: Ollama's own choice, all of them, and about half.
LOADS = (None, 99, 12)


def load(name: str) -> list[dict]:
    return [json.loads(line) for line in (QUESTIONS / f'{name}.jsonl').read_text(encoding='utf-8').splitlines()]


def build(engine_class: type, folder: str) -> tuple:
    """Index every sample document with one engine and return it with a name-to-id map."""
    from app import rag
    rag.DATA = Path(folder)
    engine = engine_class()
    documents = {}
    # evals/library holds long, repetitive documents that compete with the samples, as a real library would.
    for path in sorted([*(ROOT / 'samples').iterdir(), *(ROOT / 'evals' / 'library').iterdir()]):
        documents[path.name] = path.stem
        engine.add(USER, rag.chunks_for(rag.extract(path.read_bytes(), path.suffix), path.stem, path.name), path.stem)
    return engine, documents


def _find(engine, question: dict, ids: list[str]) -> list[dict]:
    if hasattr(engine, 'find'):
        return engine.find(USER, question['question'], ids, question['history'])
    return engine.search(USER, question['question'], ids, question['history']).sources


def _scope(question: dict, documents: dict) -> list[str]:
    """Broad questions are asked about a few selected documents. All others search the whole library."""
    return sorted(documents[name] for name in question.get('documents', documents))


def measure_search(engine, documents: dict, questions: list[dict], verbose: bool) -> dict:
    from .metrics import evidence_found, share
    rows = []
    for question in (q for q in questions if q['evidence']):
        sources = _find(engine, question, _scope(question, documents))
        found = evidence_found(question['evidence'], sources)
        rows.append({'kind': question['kind'], 'found': found, 'passages': len(sources)})
        if verbose and not all(found):
            print('  missed', question['id'], question['question'], [s['name'][:14] for s in sources])
    kinds = sorted({r['kind'] for r in rows})
    return {'questions': len(rows), 'evidence_found': share([f for r in rows for f in r['found']]),
            'complete': share([all(r['found']) for r in rows]), 'passages': round(sum(r['passages'] for r in rows) / len(rows), 1),
            'by_kind': {k: share([all(r['found']) for r in rows if r['kind'] == k]) for k in kinds}}


def _ask(engine, question: dict, ids: list[str]) -> dict:
    started, first, final = time.perf_counter(), None, {}
    for event in engine.stream(USER, question['question'], ids, question['history']):
        if event['type'] in ('token', 'done') and first is None:
            first = time.perf_counter() - started
        if event['type'] == 'done':
            final = event
    return {**final, 'first': first, 'total': time.perf_counter() - started}


def measure_answers(engine, documents: dict, questions: list[dict], verbose: bool) -> dict:
    from .metrics import declines, is_correct, middle, share
    engine.warm_up() if not hasattr(engine, 'find') else engine.model.invoke('hello')
    rows = []
    for question in questions:
        result = _ask(engine, question, _scope(question, documents))
        correct, answerable = is_correct(question, result['answer']), bool(question['evidence'])
        rows.append({'kind': question['kind'], 'correct': correct, 'answerable': answerable, 'first': result['first'], 'total': result['total'],
                     'cited': '[' in result['answer'], 'declined': declines(result['answer'])})
        if verbose and not correct:
            print('  wrong', question['id'], question['question'], '->', result['answer'][:260].replace('\n', ' / '))
    answerable, missing = [r for r in rows if r['answerable']], [r for r in rows if not r['answerable']]
    return {'questions': len(rows), 'correct': share([r['correct'] for r in rows]), 'answered_correctly': share([r['correct'] for r in answerable]),
            'declined_correctly': share([r['correct'] for r in missing]), 'with_citation': share([r['cited'] for r in answerable]),
            'by_kind': {k: share([r['correct'] for r in rows if r['kind'] == k]) for k in sorted({r['kind'] for r in rows})},
            'first_word_seconds': round(middle([r['first'] for r in rows]), 2), 'total_seconds': round(middle([r['total'] for r in rows]), 2)}


def _load_model(engine, layers: int | None) -> None:
    """Unload the chat model, so that the next question loads it again with this many layers on the graphics card."""
    import httpx
    from app.config import CHAT_MODEL, OLLAMA_URL
    httpx.post(f'{OLLAMA_URL}/api/generate', json={'model': CHAT_MODEL, 'keep_alive': 0}, timeout=60).raise_for_status()
    engine.model = engine.model.model_copy(update={'num_gpu': layers})


def measure_repeatedly(engine, documents: dict, questions: list[dict], verbose: bool, times: int) -> dict:
    """Report the run with the middle score and every score. Speed comes from the first run, which is the normal setup."""
    if times == 1:
        return measure_answers(engine, documents, questions, verbose)
    runs = []
    for layers in LOADS[:times]:
        _load_model(engine, layers)
        runs.append(measure_answers(engine, documents, questions, verbose))
        print('  layers', layers or 'automatic', 'correct', runs[-1]['correct'])
    middle_run = sorted(runs, key=lambda r: r['correct'])[len(runs) // 2]
    speed = {key: runs[0][key] for key in ('first_word_seconds', 'total_seconds')}
    return {**middle_run, **speed, 'runs': [round(r['correct'] * r['questions']) for r in runs]}


def measure_errors(engine, name: str, verbose: bool) -> dict:
    """Give the evidence check true and false statements about each document and count what it catches."""
    from app.grounding import check_statement, remembering
    from .metrics import share
    passages = engine.index(USER).passages
    rows, embed = [], remembering(engine.embeddings.embed_documents)
    for item in load(f'errors-{name}'):
        sources = [{'number': n, 'document_id': p.document_id, 'name': p.name, 'page': p.page, 'chunk': p.chunk, 'text': p.text}
                   for n, p in enumerate((p for p in passages if p.name == item['document']), 1)]
        verdict = check_statement(item['statement'], sources, embed, engine.judge)
        rows.append({**item, 'status': verdict.status})
        if verbose and (verdict.status == 'supported') != item['correct']:
            print('  ', verdict.status, verdict.score, item['error'] or 'true', '|', item['statement'], '|', verdict.reason)
    true, false = [r for r in rows if r['correct']], [r for r in rows if not r['correct']]
    return {'statements': len(rows), 'errors': len(false), 'caught': share([r['status'] != 'supported' for r in false]),
            'false_alarms': share([r['status'] != 'supported' for r in true]),
            'error_counts': {k: sum(r['error'] == k for r in false) for k in sorted({r['error'] for r in false})},
            'by_error': {k: share([r['status'] != 'supported' for r in false if r['error'] == k]) for k in sorted({r['error'] for r in false})}}


def run(stage: str, name: str, verbose: bool, systems: tuple[str, ...] = ('original', 'current'), times: int = 1) -> dict:
    from app.config import CHAT_MODEL, EMBED_MODEL
    from app.rag import Engine
    from .original import OriginalEngine
    questions = load(name)
    report = {'date': date.today().isoformat(), 'set': name, 'chat_model': CHAT_MODEL, 'embedding_model': EMBED_MODEL,
              'computer': os.getenv('EVAL_COMPUTER', platform.processor()), 'systems': {}}
    for label, engine_class in (('original', OriginalEngine), ('current', Engine)):
        if label not in systems or (stage == 'errors' and label == 'original'):
            continue
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            engine, documents = build(engine_class, folder)
            print(f'== {label}')
            result = {}
            if stage in ('search', 'all'):
                result['search'] = measure_search(engine, documents, questions, verbose)
            if stage in ('answers', 'all'):
                result['answers'] = measure_repeatedly(engine, documents, questions, verbose, times)
            if stage in ('errors', 'all') and label == 'current':
                report['errors'] = measure_errors(engine, name, verbose)
            report['systems'][label] = result
            report.setdefault('library', {'documents': len(documents), 'passages': engine.store(USER)._collection.count()})
    return report


def _saved_with(report: dict) -> dict:
    """The saved report with the new results in place of the old ones."""
    old = json.loads(RESULTS.read_text(encoding='utf-8')) if RESULTS.exists() else {'systems': {}}
    systems = {label: {**old['systems'].get(label, {}), **result} for label, result in report['systems'].items()}
    return {**old, **report, 'systems': {**old['systems'], **systems}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('stage', choices=('search', 'answers', 'errors', 'all'))
    parser.add_argument('--set', default='test', choices=('tuning', 'test'))
    parser.add_argument('--system', choices=('original', 'current'), help='measure one version only')
    parser.add_argument('--repeat', type=int, default=1, choices=(1, 3), help='answer everything this many times')
    parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--save', action='store_true', help='write evals/results.json for the Quality page')
    options = parser.parse_args()
    report = run(options.stage, options.set, not options.quiet, (options.system,) if options.system else ('original', 'current'), options.repeat)
    print(json.dumps(report, indent=2))
    if options.save:
        RESULTS.write_text(json.dumps(_saved_with(report), indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
