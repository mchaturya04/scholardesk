"""Add the task prefixes that nomic-embed-text was trained with. Ollama does not add them itself."""
from langchain_core.embeddings import Embeddings

_PREFIXES = {'nomic-embed-text': ('search_document: ', 'search_query: ')}


class TaskEmbeddings(Embeddings):
    def __init__(self, inner: Embeddings, model: str):
        self._inner = inner
        self._document, self._query = _PREFIXES.get(model.split(':')[0], ('', ''))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._inner.embed_documents([self._document + text for text in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._inner.embed_query(self._query + text)
