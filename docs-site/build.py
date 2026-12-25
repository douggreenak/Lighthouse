#!/usr/bin/env python3
"""Build the Lighthouse documentation site into a folder (default: docs-site/_site).

usage: build.py [OUT_DIR]

Needs the `markdown` package. The pages are docs-site/content/*.md plus three that live elsewhere in the
repository so there is one copy of each: the Lightroom guide, the release notes and the engine API.

The reader picks a system (Linux, Mac, Windows) and light or dark. What a page can say about that:

    ![Caption](shot:editor)                 a picture of the app: images/SYSTEM/editor.light.webp and .dark.webp
    {mac: the File menu // else: the menu}  a few words that differ
    ::: mac linux                           whole paragraphs for those systems only, up to a line with :::
    `Ctrl+Z`, `Alt`                         keys turn into Cmd and Option for the Mac by themselves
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

SYSTEMS = [("linux", "Linux"), ("mac", "Mac"), ("windows", "Windows")]
IMAGES = os.path.join(HERE, "images")

def _shot_rules():
    """One picture of the app shows: the one of the chosen system and look. Without scripts, Linux in light."""
    rules = ["html:not([data-os]) a.shot.linux.light"]
    for key, _name in SYSTEMS:
        rules += ["html[data-os=%s][data-theme=%s] a.shot.%s.%s" % (key, t, key, t) for t in ("light", "dark")]
    return ",".join(rules)


CSS = """
:root{--bg:#f7f8fa;--fg:#1c2330;--muted:#5a6578;--card:#fff;--line:#dde2ea;--accent:#c47d0a;--nav:#1d2635;--navfg:#dfe5ee}
html[data-theme=dark]{--bg:#161c27;--fg:#e6eaf1;--muted:#9aa5b8;--card:#1d2635;--line:#2d394d;--accent:#f2a93b;--nav:#10151e;--navfg:#dfe5ee}
@media (prefers-color-scheme:dark){html:not([data-theme]){--bg:#161c27;--fg:#e6eaf1;--muted:#9aa5b8;--card:#1d2635;--line:#2d394d;--accent:#f2a93b;--nav:#10151e;--navfg:#dfe5ee}}
*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--fg);display:flex;min-height:100vh}
nav{width:250px;flex:none;background:var(--nav);color:var(--navfg);padding:20px 14px;position:sticky;top:0;height:100vh;overflow:auto}
nav .brand{font-weight:700;font-size:20px;color:#fff;text-decoration:none;display:block;margin:0 8px 18px}
nav a{display:block;color:var(--navfg);text-decoration:none;padding:6px 10px;border-radius:6px}
nav a:hover{background:rgba(255,255,255,.08)}nav a.cur{background:rgba(242,169,59,.18);color:#fff;font-weight:600}
nav h4{margin:14px 10px 4px;font-size:12px;letter-spacing:.06em;text-transform:uppercase;opacity:.55}
nav .pages{display:none;font:inherit;color:#fff;background:rgba(255,255,255,.12);border:0;border-radius:6px;padding:8px 14px}
nav hr{border:0;border-top:1px solid rgba(255,255,255,.12);margin:12px 4px}
main{flex:1;min-width:0;max-width:860px;padding:36px 40px 80px}
h1{font-size:2em;margin:.2em 0 .6em}h2{margin-top:1.8em;border-bottom:1px solid var(--line);padding-bottom:.2em}
a{color:var(--accent)}img{max-width:100%;height:auto;border-radius:8px;border:1px solid var(--line)}
figure{margin:1.4em 0}figure a{display:block}figure img{display:block;margin:0 auto;max-height:640px;width:auto}
.pick{display:flex;gap:16px;justify-content:flex-end;flex-wrap:wrap;margin:-12px 0 20px;font-size:14px;color:var(--muted)}
.pick select{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:5px 8px;margin-left:6px}
.os,figure a.shot{display:none}
html:not([data-os]) .os.linux,html[data-os=linux] .os.linux,html[data-os=mac] .os.mac,html[data-os=windows] .os.windows{display:revert}
SHOTRULES{display:block}
figcaption{color:var(--muted);font-size:14px;margin-top:6px;text-align:center}
code{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:1px 5px;font-size:.92em}
pre{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;overflow:auto}pre code{border:0;padding:0;background:none}
table{border-collapse:collapse;display:block;overflow:auto}th,td{border:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}th{background:var(--card)}
footer{margin-top:60px;color:var(--muted);font-size:14px}
@media (max-width:760px){body{display:block}nav{width:auto;height:auto;position:static;padding:12px 14px}nav .brand{display:inline-block;margin:4px 8px}nav .pages{display:block;float:right}nav .links{display:none;clear:both;padding-top:8px}nav.open .links{display:block}main{padding:20px}.pick{margin:0 0 16px;justify-content:flex-start}}
""".replace("SHOTRULES", _shot_rules())

# before the page is drawn, so that nothing jumps: ?os=mac in the address, then the last choice, then this computer
HEAD_JS = """
(function(){var d=document.documentElement,g=function(k){try{return localStorage.getItem(k)}catch(e){return null}};
var q=/[?&]os=(linux|mac|windows)/.exec(location.search),p=(navigator.platform||'')+' '+navigator.userAgent;
d.dataset.os=(q&&q[1])||g('os')||(/Mac|iPhone|iPad/.test(p)?'mac':/Win/.test(p)?'windows':'linux');
var m=matchMedia('(prefers-color-scheme:dark)');
window.look=function(){var t=g('theme');d.dataset.theme=t==='light'||t==='dark'?t:m.matches?'dark':'light'};look();
if(m.addEventListener)m.addEventListener('change',look)})();
"""
FOOT_JS = """
(function(){var d=document.documentElement,o=document.getElementById('os'),t=document.getElementById('theme');
var put=function(k,v){try{localStorage.setItem(k,v)}catch(e){}};
o.value=d.dataset.os;try{t.value=localStorage.getItem('theme')||'auto'}catch(e){}
o.onchange=function(){put('os',o.value);
var y=null,h=document.querySelectorAll('main h2,main h1');for(var i=0;i<h.length;i++)if(h[i].getBoundingClientRect().top<120&&h[i].offsetParent)y=h[i];
var was=y&&y.getBoundingClientRect().top;d.dataset.os=o.value;if(y&&y.offsetParent&&scrollY>0)scrollBy(0,y.getBoundingClientRect().top-was)};
t.onchange=function(){put('theme',t.value);look()}})();
"""
PICK = ('<div class="pick"><label>Your system<select id="os">%s</select></label><label>Look<select id="theme">'
        '<option value="auto">Automatic</option><option value="light">Light</option><option value="dark">Dark</option></select></label></div>'
        % "".join('<option value="%s">%s</option>' % s for s in SYSTEMS))


def _words(m):
    """{mac: a // else: b} as one span for each."""
    left, spans = [k for k, _n in SYSTEMS], []
    for part in m.group(1).split(" // "):
        who, words = part.split(":", 1)
        who = left[:] if who.strip() == "else" else who.split()
        left = [k for k in left if k not in who]
        spans.append((who, words.strip()))
    return spans


WORDS = re.compile(r"\{((?:linux|mac|windows|else)[a-z ]*: [^{}]*)\}")


def _said(text, system):
    """`text` as it reads for one system, without markup."""
    text = WORDS.sub(lambda m: next((w for who, w in _words(m) if system in who), ""), html.unescape(text))
    return html.escape(re.sub(r"[*`]", "", text))


def _room(src):
    """The style that keeps a picture's place on the page, which would jump as pictures load otherwise."""
    with open(os.path.join(HERE, "images", src.replace("assets/", "", 1)), "rb") as f:
        b = f.read(30)
    if b[12:16] == b"VP8X":
        w, h = 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little")
    elif b[12:16] == b"VP8 ":
        w, h = int.from_bytes(b[26:28], "little") & 0x3FFF, int.from_bytes(b[28:30], "little") & 0x3FFF
    else:
        return ""
    return ' style="width:%dpx;aspect-ratio:%d/%d"' % (min(w, 640 * w // h), w, h)


def _figure(m):
    caption, name = m.group(1), m.group(2)
    links, notes = [], []
    for key, _label in SYSTEMS:
        has = os.path.exists(os.path.join(IMAGES, key, name + ".light.webp"))
        folder = key if has else "linux"
        for theme in ("light", "dark"):
            src = "assets/%s/%s.%s.webp" % (folder, name, theme)
            links.append('<a class="shot %s %s" href="%s"><img alt="%s" src="%s"%s loading="lazy"></a>' % (key, theme, src, _said(caption, key), src, _room(src)))
        notes.append('<span class="os %s">%s%s</span>' % (key, _said(caption, key), "" if has else " (Shown in the Linux app.)"))
    return "<figure>%s<figcaption>%s</figcaption></figure>" % ("".join(links), "".join(notes))


def _keys(m):
    mac = m.group(1).replace("Ctrl", "Cmd").replace("Alt", "Option").replace("Enter", "Return")
    if mac == m.group(1):
        return m.group(0)
    return '<code class="os linux windows">%s</code><code class="os mac">%s</code>' % (m.group(1), mac)


def render(text, guide):
    if guide:
        text = re.sub(r"^::: ([a-z ]+)\n(.*?)\n:::$", r'<div class="os \1" markdown="1">\n\2\n</div>', text, flags=re.M | re.S)
        # captions keep their braces until _figure has them
        text = re.sub(r"^(?!!\[).*$", lambda line: WORDS.sub(
            lambda m: "".join('<span class="os %s">%s</span>' % (" ".join(who), w) for who, w in _words(m)), line.group(0)), text, flags=re.M)
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists", "toc", "md_in_html"], output_format="html5")
    if guide:
        body = re.sub(r"<code>([^<]*)</code>", _keys, body)
        body = re.sub(r'<p><img alt="([^"]*)" src="shot:([^"]*)"\s*/?></p>', _figure, body)
    # any other picture on its own line gets its text as a caption, and opens in full size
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
            "<title>%s</title><script>%s</script><style>%s</style></head><body><nav><a class=\"brand\" href=\"index.html\">Lighthouse</a>"
            "<button class=\"pages\" aria-expanded=\"false\" onclick=\"this.setAttribute('aria-expanded',this.parentNode.classList.toggle('open'))\">Pages</button>"
            "<div class=\"links\">%s</div></nav>"
            "<main>%s%s<footer>Lighthouse is free software under the GPLv3.</footer></main><script>%s</script></body></html>"
            % (html.escape(title if name != "index" else "Lighthouse documentation"), HEAD_JS, CSS, "".join(links), PICK, body, FOOT_JS))


def main(out):
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "assets"))
    shots = os.path.join(REPO, "doc", "screenshots")
    for f in os.listdir(shots):
        if f.endswith(".jpg"):
            shutil.copy(os.path.join(shots, f), os.path.join(out, "assets", f))
    shutil.copytree(IMAGES, os.path.join(out, "assets"), dirs_exist_ok=True)      # see shots.py and native_shots.py
    for name, title, src, _head in PAGES:
        text = open(os.path.join(REPO, src), encoding="utf-8").read()
        body = fix_links(render(text, src.startswith("docs-site/")).replace('src="doc/screenshots/', 'src="assets/'), name)
        with open(os.path.join(out, name + ".html"), "w", encoding="utf-8") as f:
            f.write(page(name, title, body))
        gone = [a for a in re.findall(r'src="(assets/[^"]+)"', body) if not os.path.exists(os.path.join(out, a))]
        if gone:
            sys.exit("%s: no such picture: %s" % (src, ", ".join(gone)))
    open(os.path.join(out, ".nojekyll"), "w").close()
    print("built %d pages into %s" % (len(PAGES), out))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "_site"))
