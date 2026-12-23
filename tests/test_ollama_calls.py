"""Exercise the real LangChain and Ollama client code against canned HTTP replies, without a model."""
import json
import math
import httpx
import pytest
from app import rag
from app.verifier import Verifier, yes_share


@pytest.fixture
def ollama(monkeypatch):
    """Answer every HTTP request in this process like Ollama would, and record what was asked."""
    requests = []

    def reply(self, request):
        body = json.loads(request.read() or b'{}')
        requests.append((request.url.path, body))
        if request.url.path == '/api/embed':
            return httpx.Response(200, json={'model': 'm', 'embeddings': [[1.0, 0.0] for _ in body['input']]})
        message = {'model': 'm', 'message': {'role': 'assistant', 'content': '{"ok": true}'}, 'done': True, 'done_reason': 'stop'}
        logprobs = [{'token': 'YES', 'logprob': math.log(.3), 'top_logprobs': [{'token': 'YES', 'logprob': math.log(.3)}, {'token': 'NO', 'logprob': math.log(.6)}]}]
        return httpx.Response(200, content=json.dumps({**message, 'logprobs': logprobs}) + '\n')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', reply)
    return requests


@pytest.fixture
def engine(tmp_path, monkeypatch, ollama):
    monkeypatch.setattr(rag, 'DATA', tmp_path)
    return rag.Engine()


def test_warm_up_loads_both_models_and_keeps_them_loaded(engine, ollama):
    engine.warm_up()
    paths = {path: body for path, body in ollama}
    assert set(paths) == {'/api/embed', '/api/chat'}
    assert paths['/api/chat']['options']['num_predict'] == 1
    assert paths['/api/chat']['keep_alive'] and paths['/api/embed']['keep_alive']


def test_structured_output_sends_the_schema_and_returns_the_object(engine, ollama):
    schema = {'type': 'object', 'properties': {'ok': {'type': 'boolean'}}}
    assert engine.structured(schema, 'rules', 'text', 50) == {'ok': True}
    assert ollama[-1][1]['format'] == schema


def test_structured_output_that_was_cut_off_counts_as_empty(engine, monkeypatch):
    cut = httpx.Response(200, content=json.dumps({'model': 'm', 'message': {'role': 'assistant', 'content': '{"ok": tr'}, 'done': True}) + '\n')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', lambda self, request: cut)
    assert engine.structured({}, 'rules', 'text', 5) == {}


def test_verifier_reads_the_confidence_not_the_reply(ollama):
    assert Verifier()('The shop opens at 7.', 'The shop opens at 7.') == pytest.approx(1 / 3)
    assert ollama[0][1]['logprobs'] is True


@pytest.mark.parametrize('response', [httpx.Response(500), httpx.Response(200, json={'message': {}}), httpx.Response(200, text='no json')])
def test_verifier_gives_no_verdict_when_ollama_cannot_help(monkeypatch, response):
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', lambda self, request: response)
    assert Verifier()('text', 'claim') is None


def test_share_is_unknown_without_a_yes_or_no():
    assert yes_share([{'token': 'Maybe', 'logprob': -0.1}]) is None
