"""Keep the uploaded PDF so a citation can open the real page. Only PDFs are kept."""
import re
from pathlib import Path
from . import config

_ID = re.compile(r'[0-9a-f-]{36}')


def _path(user_id: str, document_id: str) -> Path:
    # Both IDs come from the database, and this check keeps any other value out of a file path.
    if not _ID.fullmatch(user_id) or not _ID.fullmatch(document_id):
        raise ValueError('Invalid identifier.')
    return Path(config.DATA) / 'originals' / user_id / f'{document_id}.pdf'


def save(user_id: str, document_id: str, content: bytes) -> None:
    path = _path(user_id, document_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def find(user_id: str, document_id: str) -> Path | None:
    path = _path(user_id, document_id)
    return path if path.is_file() else None


def remove(user_id: str, document_id: str) -> None:
    _path(user_id, document_id).unlink(missing_ok=True)

