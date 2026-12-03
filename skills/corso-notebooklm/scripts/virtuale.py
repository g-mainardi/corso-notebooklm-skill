"""List and download the material of a Moodle course (Virtuale UniBo) with the user's session cookie.

usage:
  MOODLE_SESSION=... python3 -I virtuale.py elenco  URL_CORSO
  MOODLE_SESSION=... python3 -I virtuale.py scarica URL_CORSO DEST [--sezioni TESTO ...]

elenco  prints every activity as "section | type | id | name".
scarica saves files (resource) and folder contents in DEST/<section>/, pages (page) as .html, and writes the
        targets of external links (url) to DEST/link.md. Forums, quizzes and the like are only listed.
        --sezioni keeps only the sections whose name contains one of the given texts. Existing files are skipped.

The cookie is the value of MoodleSession from the browser after logging in: it gives the same access as the
user's session, so it is read from the environment and never written anywhere.
"""
import html
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ITEM = re.compile(r'data-sectionname="([^"]*)"|modtype_(\w+)[^>]*?data-id="(\d+)".*?data-activityname="([^"]*)"', re.S)
# only the folder's own files: theme assets (favicon, CSS) are pluginfile links too
FOLDERFILE = re.compile(r'href="([^"]*/pluginfile\.php/\d+/mod_folder/content/\d+/([^"?]+)[^"]*)"')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def opener(follow=True):
    handlers = [] if follow else [NoRedirect]
    o = urllib.request.build_opener(*handlers)
    o.addheaders = [("Cookie", f"MoodleSession={os.environ['MOODLE_SESSION']}"), ("User-Agent", "Mozilla/5.0")]
    return o


def get(url):
    with opener().open(url, timeout=120) as r:
        return r.geturl(), r.read()


def activities(page: str):
    """(section, type, id, name) in page order."""
    section = ""
    for m in ITEM.finditer(page):
        if m.group(1) is not None:
            section = html.unescape(m.group(1))
        else:
            yield section, m.group(2), m.group(3), html.unescape(m.group(4))


def safe(name: str) -> str:
    return re.sub(r'[/\\:*?"<>|]+', "-", name).strip(" .") or "senza-nome"


def save(url: str, dest_dir: Path, name: str | None = None, fallback: str = "pagina") -> None:
    final, data = get(url)
    name = name or urllib.parse.unquote(urllib.parse.urlparse(final).path.rsplit("/", 1)[-1])
    if name.endswith(".php"):  # Moodle showed a page instead of handing over the file
        name = f"{fallback}.html"
    out = dest_dir / safe(name)
    if out.exists():
        return
    dest_dir.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    print(f"OK {out} ({len(data) / 1e6:.1f} MB)", flush=True)


def course_page(url: str) -> str:
    final, data = get(url)
    page = data.decode("utf-8", "replace")
    if "/login/" in final or "data-sectionname" not in page:
        sys.exit("ERRORE: la pagina del corso non si apre. Il cookie MoodleSession è scaduto o sbagliato: "
                 "rifai il login su Virtuale e passa il nuovo valore.")
    return page


def scarica(url: str, dest: Path, filters: list[str]) -> None:
    base = url.split("/course/")[0]
    links = []
    for section, kind, cmid, name in activities(course_page(url)):
        if filters and not any(f.lower() in section.lower() for f in filters):
            continue
        folder = dest / safe(section)
        try:
            if kind == "resource":
                save(f"{base}/mod/resource/view.php?id={cmid}&redirect=1", folder, fallback=name)
            elif kind == "folder":
                _, data = get(f"{base}/mod/folder/view.php?id={cmid}")
                for href, rel in dict.fromkeys(FOLDERFILE.findall(data.decode("utf-8", "replace"))):
                    sub = [safe(urllib.parse.unquote(p)) for p in html.unescape(rel).split("/")[:-1]]
                    save(html.unescape(href).split("?")[0], folder.joinpath(safe(name), *sub))
            elif kind == "page":
                save(f"{base}/mod/page/view.php?id={cmid}", folder, f"{name}.html")
            elif kind == "url":
                try:
                    opener(follow=False).open(f"{base}/mod/url/view.php?id={cmid}&redirect=1", timeout=60)
                    target = "(nessun redirect: apri la pagina dell'attività)"
                except urllib.error.HTTPError as e:
                    target = e.headers.get("Location", "?")
                links.append(f"- {section} | {name}: {target}")
            else:
                print(f"SALTATO {section} | {kind} | {name}")
        except Exception as e:  # one broken activity must not stop the rest
            print(f"ERRORE {section} | {kind} | {name}: {e}")
    if links:
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "link.md").write_text("# Link esterni del corso\n\n" + "\n".join(links) + "\n")
        print(f"OK {dest / 'link.md'} ({len(links)} link)")


def demo() -> None:
    page = ('<li data-sectionname="Slides &amp; notes">'
            '<li class="activity resource modtype_resource " id="module-7" data-id="7">'
            '<div class="activity-item" data-activityname="M0 Intro">'
            '<li class="activity url modtype_url" data-id="8"><div data-activityname="Repo">')
    assert list(activities(page)) == [("Slides & notes", "resource", "7", "M0 Intro"), ("Slides & notes", "url", "8", "Repo")]
    assert safe("Slides / Module 1") == "Slides - Module 1"
    folder = ('<a href="https://x/pluginfile.php/9/mod_folder/content/0/sub/es%201.txt?forcedownload=1">'
              '<link href="/pluginfile.php/1/theme_boost_union/additionalresources/0/fa.css">')
    assert FOLDERFILE.findall(folder) == [("https://x/pluginfile.php/9/mod_folder/content/0/sub/es%201.txt?forcedownload=1", "sub/es%201.txt")]


if __name__ == "__main__":
    demo()
    if len(sys.argv) < 3 or sys.argv[1] not in ("elenco", "scarica"):
        sys.exit(__doc__)
    if sys.argv[1] == "elenco":
        for row in activities(course_page(sys.argv[2])):
            print(" | ".join(row))
    else:
        args = sys.argv[4:]
        scarica(sys.argv[2], Path(sys.argv[3]), args[1:] if args[:1] == ["--sezioni"] else [])
