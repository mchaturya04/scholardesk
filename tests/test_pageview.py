"""Rendering and highlighting on the real sample PDF."""
from pathlib import Path
import pytest
from app import pageview

SAMPLE = Path(__file__).parent.parent / 'samples' / 'course-outline.pdf'


def test_render_returns_a_png_with_a_bounded_size():
    image = pageview.render(SAMPLE, 1)
    assert image.startswith(b'\x89PNG')
    assert int.from_bytes(image[16:20], 'big') <= pageview.RENDER_WIDTH + 1


def test_a_quote_is_boxed_on_its_own_line():
    first = pageview.locate(SAMPLE, 1, 'The final project is worth 40 percent of the overall grade.')
    second = pageview.locate(SAMPLE, 1, 'The written examination is worth 35 percent.')
    assert first['pages'] == 2 and len(first['boxes']) == 1 and len(second['boxes']) == 1
    box = first['boxes'][0]
    assert 0 <= box['left'] < box['right'] <= 1 and 0 <= box['top'] < box['bottom'] <= 1
    assert second['boxes'][0]['top'] > box['top']


def test_a_quote_over_two_lines_gets_two_boxes():
    found = pageview.locate(SAMPLE, 1, 'The written examination is worth 35 percent.\nWeekly assignments are worth 25 percent.')
    assert len(found['boxes']) == 2


def test_text_that_is_not_on_the_page_has_no_boxes():
    assert pageview.locate(SAMPLE, 1, 'Completely different words about something else entirely')['boxes'] == []
    assert pageview.locate(SAMPLE, 1, '')['boxes'] == []


@pytest.mark.parametrize('number', [0, 3, -1])
def test_a_page_outside_the_document_is_refused(number):
    with pytest.raises(pageview.PageMissing):
        pageview.render(SAMPLE, number)


def test_a_partly_different_quote_still_marks_the_words_that_match():
    page = list('The final project is worth 40 percent of the overall grade and more text follows here')
    assert pageview.match_spans(page, 'project is worth 40 percent of the overall mark')
