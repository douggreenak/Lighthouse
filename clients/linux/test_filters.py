#!/usr/bin/env python3
"""Tests for the library filter (no display or engine needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.filters import LibraryFilter  # noqa: E402


def main():
    f = LibraryFilter()
    assert not f.active and f.query() == {} and f.query(7) == {"film_roll": 7}
    assert LibraryFilter(sort="name").active is False, "sorting hides nothing"
    f = LibraryFilter(rating=3, color="red", rejected=True)
    assert f.active and f.query(2) == {"film_roll": 2, "rating": 3, "color": "red", "rejected": True}
    assert LibraryFilter(rating=1).active and LibraryFilter(color="blue").active

    ims = [{"imgid": 3, "path": "/p/b.jpg", "rating": 2},
           {"imgid": 1, "path": "/p/C.jpg", "rating": 5},
           {"imgid": 2, "path": "/p/a.jpg", "rating": 5, "rejected": True},
           {"imgid": 4, "path": "/q/A2.jpg"}]
    ids = lambda s: [i["imgid"] for i in LibraryFilter(sort=s).order(ims)]  # noqa: E731
    assert ids("import") == [1, 2, 3, 4]
    assert ids("name") == [2, 4, 3, 1], "case-insensitive, by file name not folder"
    assert ids("rating") == [1, 3, 4, 2], "best first, rejected last, ties by import order"
    assert LibraryFilter().query(None, "Lightroom|Collections|Trips") == {"tag": "Lightroom|Collections|Trips"}
    f = LibraryFilter(unrated=True)
    assert f.active and [i["imgid"] for i in f.order(ims)] == [4], "cull mode keeps only undecided photos"
    f = LibraryFilter(text=" a2 ")
    assert f.active and [i["imgid"] for i in f.order(ims)] == [4], "search matches part of a file name, any case"
    assert not LibraryFilter(text="  ").active
    print("filters test ok")


if __name__ == "__main__":
    main()
