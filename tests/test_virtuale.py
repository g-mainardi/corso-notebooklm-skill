"""virtuale.activities() on real Virtuale course pages.

usage: python3 -I tests/test_virtuale.py [PAGINA.html ...]       (default: tests/pagine/*.html)
       python3 -I tests/test_virtuale.py --riduci PAGINA.html > tests/pagine/NOME.html
activities() reads the page with a regex; here an HTML parser reads it by its nesting instead: every <li> with a
modtype_ class is an activity, in the section of the last <li data-sectionname>, named by the first
data-activityname inside it. The two must agree. Run it on a page just saved from Virtuale when the download looks
wrong (a Moodle update may change the markup). --riduci keeps only the course sections, and of each tag only its
name and the attributes the page structure needs: no text, links, user data or completion state, since this repo
is public.
"""
import difflib
import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills/corso-notebooklm/scripts"))
import virtuale  # noqa: E402

KEEP = {"class", "id", "data-for", "data-region", "data-id", "data-number", "data-sectionname", "data-activityname"}


class Activities(HTMLParser):
    def __init__(s):
        super().__init__(); s.depth = s.open = 0; s.section = ""; s.out = []
    def handle_starttag(s, tag, attrs):
        a = dict(attrs)
        if tag == "li":
            s.depth += 1
            if "data-sectionname" in a: s.section = a["data-sectionname"]
            if m := re.search(r"\bmodtype_(\w+)", a.get("class") or ""):
                s.open = s.depth; s.out.append([s.section, m[1], a.get("data-id"), None])
        if s.open and s.out[-1][3] is None and "data-activityname" in a:
            s.out[-1][3] = html.unescape(a["data-activityname"])  # Moodle escapes it twice
    def handle_endtag(s, tag):
        if tag == "li":
            if s.depth == s.open: s.open = 0
            s.depth -= 1


class Reduce(HTMLParser):
    def __init__(s):
        super().__init__(); s.depth = 0; s.out = []
    def handle_starttag(s, tag, attrs):
        a = dict(attrs)
        if not s.depth and not (tag == "ul" and a.get("data-for") == "course_sectionlist"):
            return
        s.depth += tag == "ul"
        # the class of a completion button says whether the user marked the activity as done
        keep = [(k, v) for k, v in attrs if k in KEEP and v is not None and not (tag == "button" and k == "class")]
        s.out.append(f"<{tag}" + "".join(f' {k}="{html.escape(v)}"' for k, v in keep) + ">")
    def handle_endtag(s, tag):
        if s.depth:
            s.out.append(f"</{tag}>")
            s.depth -= tag == "ul"


def check(page: str) -> int:
    p = Activities(); p.feed(page)
    want = [tuple(a) for a in p.out]
    got = list(virtuale.activities(page))
    assert want, "nessuna attività nella pagina: è la pagina di un corso?"
    assert got == want, "\n".join(difflib.unified_diff([str(a) for a in want], [str(a) for a in got], "parser HTML", "activities()", lineterm=""))
    return len(got)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--riduci"]:
        r = Reduce(); r.feed(Path(sys.argv[2]).read_text(encoding="utf-8"))
        print("\n".join(r.out))
        sys.exit()
    for f in sys.argv[1:] or sorted(Path(__file__).parent.glob("pagine/*.html")):
        print(f"OK {f}: {check(Path(f).read_text(encoding='utf-8'))} attività")
