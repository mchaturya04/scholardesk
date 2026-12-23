"""Draw a PDF page and find where a quote sits on it, so a citation can open the marked page."""
import ctypes
import io
import threading
import unicodedata
from pathlib import Path
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

# PDFium is not thread-safe, so every call goes through this lock.
_lock = threading.Lock()
RENDER_WIDTH = 1300
MAX_RENDER_HEIGHT = 2600
_UNITS = 100_000
_FALLBACK_WORDS = 5

Box = dict[str, float]


class PageMissing(Exception):
    """The document has no such page."""


def _open_page(document: pdfium.PdfDocument, number: int) -> pdfium.PdfPage:
    if not 1 <= number <= len(document):
        raise PageMissing
    return document[number - 1]


def render(path: Path, number: int) -> bytes:
    """Return the page as PNG bytes, with its size capped whatever the PDF claims."""
    with _lock:
        document = pdfium.PdfDocument(path)
        try:
            page = _open_page(document, number)
            width, height = page.get_size()
            scale = min(RENDER_WIDTH / max(width, 1), MAX_RENDER_HEIGHT / max(height, 1))
            image = page.render(scale=scale).to_pil().convert('RGB')
        finally:
            document.close()
    output = io.BytesIO()
    image.save(output, 'PNG')
    return output.getvalue()


def _searchable(characters: list[str]) -> tuple[str, list[int]]:
    """Letters and digits only, with the original position of each. Spacing and line breaks never match reliably."""
    text, positions = [], []
    for position, character in enumerate(characters):
        for part in unicodedata.normalize('NFKC', character).lower():
            if part.isalnum():
                text.append(part)
                positions.append(position)
    return ''.join(text), positions


def match_spans(characters: list[str], quote: str) -> list[tuple[int, int]]:
    """Find the quote on the page. If it does not match whole, mark each run of five words that does."""
    page_text, positions = _searchable(characters)
    whole = _searchable(list(quote))[0]
    if not whole:
        return []
    start = page_text.find(whole)
    if start >= 0:
        return [(positions[start], positions[start + len(whole) - 1])]
    words = [w for w in (_searchable(list(word))[0] for word in quote.split()) if w]
    spans = []
    for first in range(max(0, len(words) - _FALLBACK_WORDS + 1)):
        run = ''.join(words[first:first + _FALLBACK_WORDS])
        start = page_text.find(run)
        if start >= 0:
            spans.append((positions[start], positions[start + len(run) - 1]))
    return _merge_spans(spans)


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1] + 1:
            merged = [*merged[:-1], (merged[-1][0], max(end, merged[-1][1]))]
        else:
            merged.append((start, end))
    return merged


def _to_fraction(page: pdfium.PdfPage, x: float, y: float) -> tuple[float, float]:
    # PDFium applies page rotation and crop offsets here, so boxes line up with the rendered image.
    left, top = ctypes.c_int(), ctypes.c_int()
    pdfium_c.FPDF_PageToDevice(page, 0, 0, _UNITS, _UNITS, 0, x, y, left, top)
    return left.value / _UNITS, top.value / _UNITS


def _character_box(page: pdfium.PdfPage, text: pdfium.PdfTextPage, index: int) -> Box | None:
    left, bottom, right, top = text.get_charbox(index, loose=True)
    if right <= left or top <= bottom:
        return None
    x1, y1 = _to_fraction(page, left, bottom)
    x2, y2 = _to_fraction(page, right, top)
    return {'left': min(x1, x2), 'top': min(y1, y2), 'right': max(x1, x2), 'bottom': max(y1, y2)}


def join_line_boxes(boxes: list[Box]) -> list[Box]:
    """Turn character boxes into one box per line of text."""
    lines = []
    for box in boxes:
        last = lines[-1] if lines else None
        middle = (box['top'] + box['bottom']) / 2
        if last and last['top'] <= middle <= last['bottom'] and box['left'] >= last['left']:
            joined = {'left': last['left'], 'top': min(last['top'], box['top']),
                      'right': max(last['right'], box['right']), 'bottom': max(last['bottom'], box['bottom'])}
            lines = [*lines[:-1], joined]
        else:
            lines.append(box)
    return lines


def locate(path: Path, number: int, quote: str) -> dict:
    """Return page count, page shape, and highlight boxes as fractions of the page size."""
    with _lock:
        document = pdfium.PdfDocument(path)
        try:
            page = _open_page(document, number)
            text = page.get_textpage()
            characters = [chr(pdfium_c.FPDFText_GetUnicode(text, i) or 32) for i in range(text.count_chars())]
            boxes = []
            for start, end in match_spans(characters, quote):
                found = (_character_box(page, text, i) for i in range(start, end + 1) if not characters[i].isspace())
                boxes += join_line_boxes([box for box in found if box])
            width, height = page.get_size()
            return {'page': number, 'pages': len(document), 'ratio': round(height / max(width, 1), 4),
                    'boxes': [{key: round(value, 5) for key, value in box.items()} for box in boxes]}
        finally:
            document.close()
