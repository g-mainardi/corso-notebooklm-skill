"""Print the inner HTML of the <div> with the given id (default xwikicontent: an XWiki page body without its chrome).

usage: python3 -I contenuto_pagina.py PAGINA.html [ID_DIV] | html2text -b 0 --unicode-snob --ignore-images
"""
import sys
from html.parser import HTMLParser

class P(HTMLParser):
    def __init__(s, div_id):
        super().__init__(convert_charrefs=False); s.div_id = div_id; s.depth = 0; s.start = s.end = None
    def handle_starttag(s, tag, attrs):
        if s.end is None and tag == "div":
            if s.depth: s.depth += 1
            elif dict(attrs).get("id") == s.div_id: s.depth = 1; s.start = s.abspos()
    def handle_endtag(s, tag):
        if s.depth and tag == "div":
            s.depth -= 1
            if not s.depth: s.end = s.abspos()
    def abspos(s):
        line, col = s.getpos(); return sum(map(len, s.lines[:line - 1])) + col

def inner(t, div_id="xwikicontent"):
    # HTMLParser counts lines at "\n" only: splitlines() also breaks at U+2028, \f... and shifts every offset
    p = P(div_id); p.lines = [l + "\n" for l in t.split("\n")]; p.feed(t)
    assert p.start is not None and p.end is not None, f"div id={div_id} not found"
    return t[p.start:p.end]

def demo():
    # U+2028 and form feeds turn up in wiki text pasted from PDFs or Word
    t = '<p>a b\x0cc</p>\n<div id="x"><div>corpo</div></div><footer>piede</footer>'
    assert inner(t, "x") == '<div id="x"><div>corpo</div>', inner(t, "x")

if __name__ == "__main__":
    demo()
    print(inner(open(sys.argv[1], encoding="utf-8").read(), *sys.argv[2:3]))
