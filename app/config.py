"""Environment-based configuration. All persistent application state lives in DATA_DIR."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv('DATA_DIR', str(ROOT / 'data'))).resolve()
OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434')
CHAT_MODEL = os.getenv('CHAT_MODEL', 'llama3.2:3b')
EMBED_MODEL = os.getenv('EMBED_MODEL', 'nomic-embed-text')
SECURE_COOKIES = os.getenv('SECURE_COOKIES', 'false').lower() == 'true'
REGISTRATION_OPEN = os.getenv('REGISTRATION_OPEN', 'true').lower() == 'true'
# Header in which the active tunnel reports the visitor's IP. The launchers set it; blank means no tunnel.
CLIENT_IP_HEADER = os.getenv('CLIENT_IP_HEADER', '')
MAX_UPLOAD = 10 * 1024 * 1024
MAX_DOCS = 30
MAX_CHARS = 300_000
MAX_USERS = 100
SESSION_SECONDS = 12 * 60 * 60
MODEL_WAIT_SECONDS = 45
MAX_WAITING = 16
