"""Read text out of uploads and split it into passages."""
import io
import zipfile
from docx import Document as WordDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from .config import MAX_CHARS

MAX_PDF_PAGES = 200
MAX_EXPANDED_DOCX = 40 * 1024 * 1024
CHUNK_SIZE = 900
CHUNK_OVERLAP = 160
TOO_LONG = 'Document is too long. Split it into smaller files (300,000 characters each).'

Pages = list[tuple[int, str]]


def _pdf_pages(content: bytes) -> Pages:
    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted:
        raise ValueError('Password-protected PDFs are not supported. Upload an unlocked copy.')
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ValueError(f'Use PDFs with at most {MAX_PDF_PAGES} pages.')
    pages, length = [], 0
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ''
        length += len(text)
        if length > MAX_CHARS:
            raise ValueError(TOO_LONG)
        pages.append((number, text))
    return pages


def _word_pages(content: bytes) -> Pages:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_EXPANDED_DOCX:
            raise ValueError('The expanded Word document is too large.')
    document = WordDocument(io.BytesIO(content))
    # Paragraphs and table cells follow Word's body order. Word page numbers are not stable.
    parts = []
    for child in document.element.body.iterchildren():
        if child.tag.endswith('}p'):
            parts.append(Paragraph(child, document).text)
        elif child.tag.endswith('}tbl'):
            parts.extend(' | '.join(cell.text for cell in row.cells) for row in Table(child, document).rows)
    return [(0, '\n'.join(parts))]


def _text_pages(content: bytes) -> Pages:
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('Save text files using UTF-8 encoding, then upload again.') from None
    if '\x00' in text:
        raise ValueError('This file does not appear to contain plain text.')
    return [(0, text)]


def extract(content: bytes, suffix: str) -> Pages:
    """Return (page number, text) pairs. Page 0 means the format has no stable page numbers."""
    reader = {'.pdf': _pdf_pages, '.docx': _word_pages}.get(suffix, _text_pages)
    pages = reader(content)
    if sum(len(text) for _, text in pages) > MAX_CHARS:
        raise ValueError(TOO_LONG)
    if not any(text.strip() for _, text in pages):
        raise ValueError('No readable text found. Scanned PDFs need OCR before uploading.')
    return pages


def chunks_for(pages: Pages, document_id: str, name: str) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    parts = [(page, part) for page, text in pages for part in splitter.split_text(text)]
    return [Document(page_content=part, metadata={'document_id': document_id, 'name': name, 'page': page, 'chunk': number})
            for number, (page, part) in enumerate(parts, 1)]
