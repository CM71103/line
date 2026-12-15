from app import chain


def test_split_and_wake():
    t = "Hey Line, open YouTube, GitHub and Maps, open the calculator and search 30 plus 44, and open Zomato on my phone"
    assert chain.split(t) == ["open YouTube", "open GitHub", "open Maps", "open the calculator", "search 30 plus 44", "open Zomato on my phone"]
    assert chain.split("open youtube and gmail") == ["open youtube", "open gmail"]
    assert chain.strip_wake("hey line open maps") == "open maps"


def test_classify():
    assert chain.classify("open YouTube, GitHub and Maps")["kind"] == "web"
    assert len(chain.classify("open YouTube, GitHub and Maps")["urls"]) == 3
    assert chain.classify("open maps")["urls"] == ["https://maps.google.com/"]
    p = chain.classify("open Zomato on my phone")
    assert p["kind"] == "phone" and p["app"].lower() == "zomato"
    q = chain.classify("play lofi on youtube on my phone")
    assert q["kind"] == "phone" and q["play"] and q["search"] == "lofi"
    assert chain.classify("search pizza on maps")["urls"][0].endswith("pizza")
    assert chain.classify("search 30 plus 44")["kind"] == "app"
    assert chain.classify("dance wildly")["kind"] == "unknown"


def test_move_and_regions():
    from app import windows_layout as wl
    assert wl.region_of("the right top corner") == "top right"
    assert wl.region_of("left side") == "left" and wl.region_of("bottom left") == "bottom left"
    m = chain.classify("move YouTube to the right top")
    assert m["kind"] == "move" and m["region"] == "top right" and m["name"].lower() == "youtube"
    assert chain.is_move("Hey Line, put gmail in the bottom left corner")


def test_open_list_splits_into_sites_and_apps():
    assert chain.split("open YouTube, GitHub, Maps and the calculator") == ["open YouTube", "open GitHub", "open Maps", "open the calculator"]
