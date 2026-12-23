"""Ask the local model whether a passage supports a sentence, and read its confidence instead of its reply.

Asked for a plain yes or no, llama3.2:3b says no to most true statements. The probability it gives to
YES is still much higher for true statements than for false ones, so a low threshold separates them.
The threshold was chosen on evals/questions/errors-tuning.jsonl and is reported on errors-test.jsonl.
"""
import logging
import math
import httpx
from .config import CHAT_MODEL, KEEP_ALIVE, OLLAMA_URL

logger = logging.getLogger('scholardesk')

SUPPORTS_AT = 0.2
_RULES = ('Decide whether the passage supports the claim. Reply YES if the passage says the same thing in any words. '
          'Reply NO if any detail is different or missing.')
_EXAMPLES = (
    ('The shop opens at 7 AM. It sells bread and milk.', 'Bread is sold in the shop.', 'YES'),
    ('The shop opens at 7 AM. It sells bread and milk.', 'The shop opens at 8 AM.', 'NO'),
    ('Maria runs the kitchen, and Omar drives the van.', 'Omar runs the kitchen.', 'NO'),
    ('Maria runs the kitchen, and Omar drives the van.', 'The van is driven by Omar.', 'YES'),
    ('Dogs are not allowed in the garden.', 'You may bring a dog into the garden.', 'NO'),
    ('Dogs are not allowed in the garden.', 'The garden is closed to dogs.', 'YES'))


def _case(passage: str, claim: str) -> str:
    return f'Passage: {passage}\nClaim: {claim}'


def _messages(passage: str, claim: str) -> list[dict]:
    examples = [message for text, statement, reply in _EXAMPLES
                for message in ({'role': 'user', 'content': _case(text, statement)}, {'role': 'assistant', 'content': reply})]
    return [{'role': 'system', 'content': _RULES}, *examples, {'role': 'user', 'content': _case(passage, claim)}]


def yes_share(top: list[dict]) -> float | None:
    """How much of the YES/NO probability went to YES."""
    weight = {word: sum(math.exp(t['logprob']) for t in top if t['token'].strip().upper() == word) for word in ('YES', 'NO')}
    total = weight['YES'] + weight['NO']
    return weight['YES'] / total if total else None


class Verifier:
    def __init__(self, client: httpx.Client | None = None):
        self._client = client or httpx.Client(base_url=OLLAMA_URL, timeout=60, trust_env=False)

    def __call__(self, passage: str, claim: str) -> float | None:
        """Return the model's confidence that the passage supports the claim, or None if it cannot say."""
        body = {'model': CHAT_MODEL, 'stream': False, 'messages': _messages(passage, claim), 'logprobs': True, 'top_logprobs': 10,
                'keep_alive': KEEP_ALIVE, 'options': {'temperature': 0, 'num_predict': 1, 'num_ctx': 4096}}
        try:
            response = self._client.post('/api/chat', json=body)
            response.raise_for_status()
            # Ollama before 0.12.11 ignores the logprobs option, and the text rules decide alone.
            return yes_share(response.json()['logprobs'][0]['top_logprobs'])
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            logger.warning('Evidence check fell back to text rules.', exc_info=True)
            return None
