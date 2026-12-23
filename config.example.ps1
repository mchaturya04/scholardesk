# Copy to config.ps1 to override defaults. Never share data/ or runtime/ in a submission.
$env:CHAT_MODEL = 'llama3.2:3b'
$env:EMBED_MODEL = 'nomic-embed-text'
$env:OLLAMA_URL = 'http://127.0.0.1:11434'
$env:REGISTRATION_OPEN = 'true'
# Keep the existing embedding model after documents are indexed.
# $env:DATA_DIR = 'D:\ScholarDesk-data'
