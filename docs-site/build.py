#!/usr/bin/env python3
"""Build the Lighthouse documentation site into a folder (default: docs-site/_site).

usage: build.py [OUT_DIR]

Needs the `markdown` package. The pages are docs-site/content/*.md plus three that live elsewhere in the
repository so there is one copy of each: the Lightroom guide, the release notes and the engine API.
"""
import html
import os
import re
import shutil
import sys

import markdown

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# (file name without .html, title, source path relative to the repository)
PAGES = [
    # (file name without .html, title, source path relative to the repository, heading it starts in the menu)
    ("index", "Lighthouse", "docs-site/content/index.md", None),
    ("install", "Install", "docs-site/content/install.md", "Start"),
    ("getting-started", "Getting started", "docs-site/content/getting-started.md", None),
    ("lightroom", "Moving from Lightroom", "doc/MIGRATING_FROM_LIGHTROOM.md", None),
    ("import", "Importing photos", "docs-site/content/import.md", "Library"),
    ("library", "The library", "docs-site/content/library.md", None),
    ("culling", "Culling photos", "docs-site/content/culling.md", None),
    ("editing", "Developing a photo", "docs-site/content/editing.md", "Develop"),
    ("tone", "Tone and white balance", "docs-site/content/tone.md", None),
    ("color", "Color", "docs-site/content/color.md", None),
    ("detail", "Detail, effects, geometry", "docs-site/content/detail.md", None),
    ("crop", "Crop and straighten", "docs-site/content/crop.md", None),
    ("local", "Masks", "docs-site/content/local.md", None),
    ("subject", "Select subject", "docs-site/content/subject.md", None),
    ("spots", "Spot removal", "docs-site/content/spots.md", None),
    ("presets", "Presets and syncing", "docs-site/content/presets.md", None),
    ("merge", "HDR and panoramas", "docs-site/content/merge.md", None),
    ("more", "Export and print", "docs-site/content/more.md", "Share and view"),
    ("views", "Survey, slideshow, map", "docs-site/content/views.md", None),
    ("tablet", "iPad and phone controls", "docs-site/content/tablet.md", None),
    ("projects", "Projects and backups", "docs-site/content/projects.md", "Reference"),
    ("shortcuts", "Keyboard shortcuts", "docs-site/content/shortcuts.md", None),
    ("comparison", "Compared with Lightroom", "docs-site/content/comparison.md", None),
    ("limits", "Known limits", "docs-site/content/limits.md", None),
    ("troubleshooting", "Troubleshooting", "docs-site/content/troubleshooting.md", None),
    ("changelog", "Release notes", "CHANGELOG.md", None),
    ("engine-api", "Engine API (developers)", "doc/ENGINE_API.md", None),
]

CSS = """
:root{--bg:#f7f8fa;--fg:#1c2330;--muted:#5a6578;--card:#fff;--line:#dde2ea;--accent:#c47d0a;--nav:#1d2635;--navfg:#dfe5ee}
@media (prefers-color-scheme:dark){:root{--bg:#161c27;--fg:#e6eaf1;--muted:#9aa5b8;--card:#1d2635;--line:#2d394d;--accent:#f2a93b;--nav:#10151e;--navfg:#dfe5ee}}
*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--fg);display:flex;min-height:100vh}
nav{width:250px;flex:none;background:var(--nav);color:var(--navfg);padding:20px 14px;position:sticky;top:0;height:100vh;overflow:auto}
nav .brand{font-weight:700;font-size:20px;color:#fff;text-decoration:none;display:block;margin:0 8px 18px}
nav a{display:block;color:var(--navfg);text-decoration:none;padding:6px 10px;border-radius:6px}
nav a:hover{background:rgba(255,255,255,.08)}nav a.cur{background:rgba(242,169,59,.18);color:#fff;font-weight:600}
nav h4{margin:14px 10px 4px;font-size:12px;letter-spacing:.06em;text-transform:uppercase;opacity:.55}
nav hr{border:0;border-top:1px solid rgba(255,255,255,.12);margin:12px 4px}
main{flex:1;min-width:0;max-width:860px;padding:36px 40px 80px}
h1{font-size:2em;margin:.2em 0 .6em}h2{margin-top:1.8em;border-bottom:1px solid var(--line);padding-bottom:.2em}
a{color:var(--accent)}img{max-width:100%;height:auto;border-radius:8px;border:1px solid var(--line)}
figure{margin:1.4em 0}figure a{display:block}figure img{display:block;margin:0 auto;max-height:640px;width:auto}
figcaption{color:var(--muted);font-size:14px;margin-top:6px;text-align:center}
code{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:1px 5px;font-size:.92em}
pre{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;overflow:auto}pre code{border:0;padding:0;background:none}
table{border-collapse:collapse;display:block;overflow:auto}th,td{border:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}th{background:var(--card)}
footer{margin-top:60px;color:var(--muted);font-size:14px}
@media (max-width:760px){body{display:block}nav{width:auto;height:auto;max-height:36vh;position:static}main{padding:20px}}
"""


def render(text):
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists", "toc"], output_format="html5")
    # a picture on its own line gets its text as a caption, and opens in full size
    return re.sub(r'<p><img alt="([^"]*)" src="([^"]*)"\s*/?></p>',
                  r'<figure><a href="\2"><img alt="\1" src="\2" loading="lazy"></a><figcaption>\1</figcaption></figure>', body)


def fix_links(body, current):
    """Links to the repository's own .md files point at the pages that carry them, or at GitHub."""
    pages = {os.path.basename(src): name for name, _t, src, _h in PAGES}

    def swap(m):
        target = m.group(1)
        base = os.path.basename(target.split("#")[0])
        if base in pages:
            return 'href="%s.html"' % pages[base]
        if target.startswith(("http", "#", "mailto:", "assets/")) or target.endswith(".html"):
            return m.group(0)
        return 'href="https://github.com/douggreenak/Lighthouse/blob/main/%s"' % target.lstrip("./")
    return re.sub(r'href="([^"]+)"', swap, body)


def page(name, title, body):
    links = []
    for n, t, _src, head in PAGES:
        cls = ' class="cur"' if n == name else ""
        if head:
            links.append('<h4>%s</h4>' % html.escape(head))
        links.append('<a href="%s.html"%s>%s</a>' % (n, cls, html.escape(t)))
    links.append('<hr><a href="https://github.com/douggreenak/Lighthouse">Source on GitHub</a>')
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>%s</title><style>%s</style></head><body><nav><a class=\"brand\" href=\"index.html\">Lighthouse</a>%s</nav>"
            "<main>%s<footer>Lighthouse is free software under the GPLv3.</footer></main></body></html>"
            % (html.escape(title if name != "index" else "Lighthouse documentation"), CSS, "".join(links), body))


def main(out):
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "assets"))
    for shots in (os.path.join(REPO, "doc", "screenshots"), os.path.join(HERE, "images")):      # images: see shots.py
        for f in os.listdir(shots):
            if f.endswith(".jpg"):
                shutil.copy(os.path.join(shots, f), os.path.join(out, "assets", f))
    for name, title, src, _head in PAGES:
        text = open(os.path.join(REPO, src), encoding="utf-8").read()
        body = fix_links(render(text).replace('src="doc/screenshots/', 'src="assets/'), name)
        with open(os.path.join(out, name + ".html"), "w", encoding="utf-8") as f:
            f.write(page(name, title, body))
        gone = [a for a in re.findall(r'src="(assets/[^"]+)"', body) if not os.path.exists(os.path.join(out, a))]
        if gone:
            sys.exit("%s: no such picture: %s" % (src, ", ".join(gone)))
    open(os.path.join(out, ".nojekyll"), "w").close()
    print("built %d pages into %s" % (len(PAGES), out))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "_site"))
