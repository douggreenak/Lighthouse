"""Stacks: photos shown as one in the grid until the stack is opened."""


def collapse(images, opened):
    """(`images` with closed stacks cut down to one photo each, {imgid of that photo: how many the stack holds}).

    `images` are list_images answers; `opened` holds the top ids of the stacks shown in full. The top photo stands for
    its stack, or the first one listed when a filter or folder leaves the top out.
    """
    members = {}
    for im in images:
        if im.get("stack"):
            members.setdefault(im["stack"], []).append(im["imgid"])
    faces, counts = {}, {}
    for top, ids in members.items():
        if len(ids) > 1:
            faces[top] = top if top in ids else ids[0]
            counts[faces[top]] = len(ids)
    shown = [im for im in images
             if im.get("stack") not in faces or im["stack"] in opened or faces[im["stack"]] == im["imgid"]]
    return shown, counts


def import_order(images):
    """`images` as they came in, a stack where its first photo did: a copy made later is beside its original."""
    first = {}
    for im in images:
        if im.get("stack"):
            first[im["stack"]] = min(im["imgid"], first.get(im["stack"], im["imgid"]))
    return sorted(images, key=lambda im: (first.get(im.get("stack"), im["imgid"]), im.get("stack") != im["imgid"], im["imgid"]))
