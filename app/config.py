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
# How long Ollama keeps a model in memory. Loading it again can take most of a minute.
KEEP_ALIVE = os.getenv('KEEP_ALIVE', '60m')
# Header in which the active tunnel reports the visitor's IP. The launchers set it; blank means no tunnel.
CLIENT_IP_HEADER = os.getenv('CLIENT_IP_HEADER', '')
# Classmates on one campus network share an address, so per-address limits must fit a whole class.
REGISTER_PER_HOUR = int(os.getenv('REGISTER_PER_HOUR', '60'))
LOGIN_PER_5_MINUTES = int(os.getenv('LOGIN_PER_5_MINUTES', '60'))
MAX_UPLOAD = 10 * 1024 * 1024
MAX_DOCS = 30
MAX_CHARS = 300_000
MAX_USERS = 100
# Passages the model reads for a focused question, and for one that spans the whole library.
FOCUSED_PASSAGES = 6
BROAD_PASSAGES = 9
# How long a question waits while showing its place in line, and how long every other request waits.
QUEUE_SECONDS = 120
MODEL_WAIT_SECONDS = 45
# Each waiting request holds a server thread, so the line is bounded to keep the rest of the app responsive.
MAX_WAITING = 16
SESSION_SECONDS = 12 * 60 * 60
