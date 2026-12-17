from app import instant


def label(t):
    m = instant.match(t)
    return m[0] if m else None


def test_instant_commands_match_whole_sentences():
    assert label("scroll down") == "Scrolling down"
    assert label("Hey Line, scroll down a bit.") == "Scrolling a little"
    assert label("please go back") == "Going back"
    assert label("next tab") == "Next tab"
    assert label("zoom in") == "Zooming in"
    assert label("pause the video") == "Play / pause"


def test_longer_requests_fall_through_to_the_agent():
    assert label("scroll a bit and open the first video") is None
    assert label("open youtube") is None
    assert label("close this tab") is None
    assert label("stop") is None


def test_more_repeats_only_after_a_recent_command():
    instant._last.update(action=None, at=0.0, label="")
    assert label("a little more") is None
    instant._last.update(action=("wheel", -3), at=__import__("time").monotonic(), label="Scrolling a little")
    assert label("a little more") == "Scrolling a little"


def test_youtube_pick_reads_the_search_from_the_window_title():
    assert instant._youtube_query("(12) Varun Mayya - YouTube - Brave") == "Varun Mayya"
    assert instant._youtube_query("YouTube - Brave") == ""
    assert instant._youtube_query("GitHub - Brave") == ""
    assert instant._PICK.match(instant._norm("Hey Line, open the first video."))
    assert instant._PICK.match(instant._norm("play the second one"))
    assert not instant._PICK.match(instant._norm("open the first video of MrBeast on YouTube and like it"))
