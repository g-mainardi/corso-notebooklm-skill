"""Flatten Hugo/reveal.js slide sources into plain Markdown for NotebookLM.

usage: python3 -I hugo2md.py REPO PAGE.md OUT.md "Title" "Source URL"
"""
import os
import re
import sys
from pathlib import Path

NAMES = {"tick": "✔", "cross": "✘", "forum_project": "Projects forum"}  # icons / typos; the rest is read from the repo


def shortcode_text(repo: Path, name: str) -> str:
    """Value of a constant shortcode (year, URLs, names) as defined in the repo itself, or ''."""
    for ext in ("html", "md"):
        f = repo / "layouts" / "shortcodes" / f"{name}.{ext}"
        if f.exists() and "{{" not in (t := f.read_text(encoding="utf-8")):
            return re.sub(r"<[^>]+>", "", t).strip()
    return NAMES.get(name, "")
SC = re.compile(r"\{\{[<%]\s*(/?)([\w-]+)((?:[^%>}]|\"[^\"]*\")*?)\s*[%>]\}\}")
ARG = re.compile(r'([\w-]+)\s*=\s*"([^"]*)"|"([^"]*)"')
LANG = {".py": "python", ".puml": "plantuml", ".pu": "plantuml", ".toml": "toml", ".yml": "yaml", ".md": "markdown"}


def args(s):
    named, pos = {}, []
    for k, v, p in ARG.findall(s):
        if k:
            named[k] = v
        else:
            pos.append(p)
    return named, pos


def convert(repo: Path, page: Path) -> str:
    text = page.read_text(encoding="utf-8").lstrip()
    text = re.sub(r"\A\+\+\+.*?\+\+\+\s*|\A---\n.*?\n---\s*", "", text, flags=re.S)  # front matter
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)  # hidden notes, not shown on slides

    def sub(m):
        close, name, raw = m.group(1), m.group(2), m.group(3)
        a, pos = args(raw)
        if close:
            return "```" if name == "plantuml" else ""
        if name == "plantuml":
            return "```plantuml"
        if name == "import":
            return ""  # reusable headers/footers: authors, print link, "thanks"
        if name == "code":
            rel = a["path"]
            # only files of the repo: an absolute path, ../ or a symlink out of it would upload a file of this PC
            f = next((p for p in (repo / rel, page.parent / rel)
                      if p.exists() and p.resolve().is_relative_to(repo.resolve())), None)
            if f is None:
                return f"[code: {rel}]"
            lines = f.read_text(encoding="utf-8").splitlines()
            lo, hi = int(a.get("from", 1)) - 1, int(a.get("to", len(lines)))
            return f"```{LANG.get(f.suffix, '')}\n# {rel}\n" + "\n".join(lines[lo:hi]) + "\n```"
        if name == "image":
            alt = a.get("alt", "").strip()
            return f"[Figure: {alt or Path(a.get('src', '')).name}]"
        if name == "github-url":
            url = f"https://github.com/{a.get('owner', 'unibo-fc-isi-ds')}/{a.get('repo', 'slides-module2')}"
            return url + (f"/blob/{a.get('branch', 'master')}/{a['path']}" if "path" in a else "")
        if name == "youtube":
            return f"https://www.youtube.com/watch?v={a.get('id', pos[0] if pos else '')}"
        if name == "emoji":
            return f":{pos[0]}:" if pos else ""
        return shortcode_text(repo, name)  # constants, or '' for layout-only ones (col, section, fragment, ...)

    text = SC.sub(sub, text)
    text = re.sub(r"<br\s*/?>", "", text)
    text = re.sub(r"<i class=\"fa[^\"]*\"[^>]*></i>", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def demo():
    md = '{{< image src="a/b.png" alt="Sockets" >}} {{% gc %}} {{< github-url path="x/y.py" >}}\n{{<plantuml>}}\nA->B\n{{</plantuml>}}'
    assert len(SC.findall(md)) == 5, SC.findall(md)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = Path(d, "p.md")
        p.write_text("+++\ntitle='x'\n+++\n" + md + " {{< academic_year >}} {{% col %}}", encoding="utf-8")
        Path(d, "layouts/shortcodes").mkdir(parents=True)
        Path(d, "layouts/shortcodes/gc.html").write_text('<a href="mailto:x">Giovanni Ciatto</a>\n')
        Path(d, "layouts/shortcodes/academic_year.html").write_text("A.Y. 2024/2025")
        Path(d, "layouts/shortcodes/col.html").write_text("<div>{{ .Inner }}</div>")
        # the repo is someone else's: a code path out of it must not put a file of this PC in the notebook
        me = Path(__file__).resolve()
        Path(d, "x.py").write_text("a = 1\nb = 2\n")
        p.write_text(p.read_text() + ' {{< code path="x.py" from="2" >}} {{< code path="%s" >}} {{< code path="%s" >}}'
                     % (me, os.path.relpath(me, d)), encoding="utf-8")
        r = convert(Path(d), p)
    assert "[Figure: Sockets]" in r and "Giovanni Ciatto" in r and "```plantuml\nA->B\n```" in r, r
    assert "blob/master/x/y.py" in r and "title=" not in r, r
    assert "A.Y. 2024/2025" in r and "Inner" not in r, r
    assert "```python\n# x.py\nb = 2\n```" in r and "Flatten Hugo" not in r and f"[code: {me}]" in r, r


if __name__ == "__main__":
    demo()
    if len(sys.argv) == 6:
        repo, page, out, title, url = sys.argv[1:]
        body = convert(Path(repo), Path(page))
        Path(out).write_text(f"# {title}\n\nSource: {url}\n\n{body}", encoding="utf-8")
