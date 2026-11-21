from app.textutil import plain


def test_markdown_is_stripped_and_bullets_become_lines():
    raw = ("The main headlines for **November 21**: - **U.S. trade:** Trump praised India's growth, *The Hindu* reports. "
           "- **India–China:** a panel said Beijing is pressuring India, reports *NDTV*.")
    out = plain(raw)
    assert "**" not in out and "*The" not in out and "*NDTV*" not in out
    assert out.count("\n") == 2 and "• U.S. trade:" in out and "• India–China:" in out
    assert out.startswith("The main headlines for November 21:")


def test_plain_text_is_left_alone_and_links_keep_their_words():
    assert plain("Your rent is ₹30,000, due on the 1st.") == "Your rent is ₹30,000, due on the 1st."
    assert plain("See [the report](https://example.com/r) now") == "See the report now"
    assert plain("2 * 3 = 6 and 5*4 = 20") == "2 * 3 = 6 and 5*4 = 20"          # arithmetic is not italics
    assert plain("# Title\n`code`") == "Title\ncode"
