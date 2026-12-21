"""Reading the vision model's answer off the 0-1000 grid, not as image pixels.

Google's OpenAI-compatible endpoint answers points on a 1000x1000 grid whatever image size it is given: a marker at
(200, 150) of an 1100x652 image came back as (182, 230) on every try. Read as pixels, every click landed about a fifth
of the screen too low, which is why "click on the second video" opened nothing.
"""
from app import screen_click


def test_a_grid_answer_becomes_pixels_of_the_image_it_was_shown():
    assert screen_click._pixels({"x": 500, "y": 500}, 1100, 652) == (550, 326)
    assert screen_click._pixels({"x": 0, "y": 0}, 1936, 1148) == (0, 0)
    assert screen_click._pixels({"x": 1000, "y": 1000}, 560, 400) == (560, 400)


def test_the_measured_gemini_answer_lands_on_the_marker():
    """The real numbers from the probe: a marker at (200, 150) answered as (182, 231)."""
    assert screen_click._pixels({"x": 182, "y": 231}, 1100, 652) == (200, 151)


def test_no_point_is_no_point():
    assert screen_click._pixels({"x": None}, 100, 100) is None
    assert screen_click._pixels({}, 100, 100) is None
    assert screen_click._pixels({"x": True, "y": 5}, 100, 100) is None
