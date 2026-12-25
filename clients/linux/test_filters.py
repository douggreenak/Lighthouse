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
    copies = [{"imgid": 1, "path": "/p/a.jpg", "stack": 5}, {"imgid": 2, "path": "/p/b.jpg"}, {"imgid": 5, "path": "/p/a.jpg", "stack": 5}]
    assert [i["imgid"] for i in LibraryFilter().order(copies)] == [5, 1, 2], "a copy made later is beside its original"
    assert ids("name") == [2, 4, 3, 1], "case-insensitive, by file name not folder"
    nat = [{"imgid": i, "path": "/x/" + n} for i, n in enumerate(["IMG_10.jpg", "IMG_2.jpg", "img_1.jpg", "IMG_2b.jpg"], 1)]
    assert [i["imgid"] for i in LibraryFilter(sort="name").order(nat)] == [3, 2, 4, 1], "IMG_2 comes before IMG_10"
    assert ids("rating") == [1, 3, 4, 2], "best first, rejected last, ties by import order"
    assert LibraryFilter().query(None, "Lightroom|Collections|Trips") == {"tag": "Lightroom|Collections|Trips"}
    f = LibraryFilter(unrated=True)
    assert f.active and [i["imgid"] for i in f.order(ims)] == [4], "cull mode keeps only undecided photos"
    f = LibraryFilter(text=" a2 ")
    assert f.active and [i["imgid"] for i in f.order(ims)] == [4], "search matches part of a file name, any case"
    assert not LibraryFilter(text="  ").active
    from lighthouse_gtk.filters import apply_view, view_counts
    assert apply_view({"film_roll": 3}, "rejected") == {"film_roll": 3, "rejected": True}
    assert apply_view({}, "label:red") == {"color": "red"}
    assert apply_view({"rating": 4}, "stars:2") == {"rating": 4}, "the stricter rating wins"
    assert apply_view({"rating": 1}, "stars:3") == {"rating": 3}
    assert apply_view({"x": 1}, None) == {"x": 1}
    c = view_counts([{"rating": 3, "color_labels": ["Red"]}, {"rating": 5, "rejected": True, "color_labels": ["red", "blue"]},
                     {"rating": 1}])
    assert c["rejected"] == 1 and c["label:red"] == 2 and c["label:blue"] == 1, c
    assert c["stars:1"] == 2 and c["stars:3"] == 1 and c["stars:4"] == 0, "rejected photos do not count as starred"
    
from lighthouse_gtk.filters import apply_view, view_counts  # noqa: E402
assert apply_view({}, "flagged") == {"tag": "Lighthouse|Flagged"}
assert view_counts([{"flagged": True}, {}, {"flagged": True, "rejected": True}])["flagged"] == 2
print("filters test ok")


if __name__ == "__main__":
    main()
