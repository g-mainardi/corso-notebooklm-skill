"""List and download the material of a Moodle course (Virtuale UniBo) with the user's session cookie.

usage:
  python3 -I virtuale.py elenco  URL_CORSO
  python3 -I virtuale.py scarica URL_CORSO DEST [--sezioni TESTO ...]

elenco  prints every activity as "section | type | id | name".
scarica saves files (resource) and folder contents in DEST/<section>/, pages (page) as .html, and writes the
        targets of external links (url) to DEST/link.md. Forums, quizzes and the like are only listed.
        --sezioni keeps only the sections whose name contains one of the given texts. Existing files are skipped.

Authentication is the MoodleSession cookie of a browser where the user is logged in to Virtuale. It is taken from
the MOODLE_SESSION environment variable if set, otherwise read from the browsers on this computer: every Chrome,
Chromium, Brave, Edge and Firefox profile is searched (Flatpak installs included), the candidates are tried from
the most recently used and the first one that opens the course page wins. Chrome cookies are decrypted with the key
in the system keyring (the Secret Service, e.g. GNOME Keyring, through secret-tool on Linux; the Keychain on macOS,
which may ask for permission); on Windows Chrome encrypts them so that only Chrome can read them, so there use
Firefox or MOODLE_SESSION. The cookie gives the same access as the user's session: it is kept in memory only, never
printed or written, and sent only to https://virtuale.unibo.it, redirects included.
"""
import functools
import glob
import hashlib
import html
import os
import platform
import re
import sqlite3
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ITEM = re.compile(r'data-sectionname="([^"]*)"|modtype_(\w+)[^>]*?data-id="(\d+)".*?data-activityname="([^"]*)"', re.S)
# only the folder's own files on Virtuale: theme assets (favicon, CSS) are pluginfile links too, and a link elsewhere
# with that path in its query would make the script fetch it (a service on this machine, say) as course material
FOLDERFILE = re.compile(r'href="(https://virtuale\.unibo\.it/pluginfile\.php/\d+/mod_folder/content/\d+/([^"?]+)[^"]*)"')


HOST = "virtuale.unibo.it"
COURSE = f"https://{HOST}/course/view.php?id="
SESSION_ID = re.compile(r"[A-Za-z0-9,-]+")  # what PHP puts in a session id
ON_VIRTUALE = re.compile(rf"https://{re.escape(HOST)}/(?!login/)")  # where a download may end: not a login page
COOKIE = {"value": os.environ.get("MOODLE_SESSION", "").strip()}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class MoodleCookie(urllib.request.BaseHandler):
    """The session cookie on every request to Virtuale over https, redirects included, and on no other."""
    def https_request(self, req):
        if req.full_url.startswith(f"https://{HOST}/"):
            req.add_unredirected_header("Cookie", f"MoodleSession={COOKIE['value']}")
        return req


def opener(follow=True):
    handlers = [MoodleCookie] if follow else [MoodleCookie, NoRedirect]
    o = urllib.request.build_opener(*handlers)
    o.addheaders = [("User-Agent", "Mozilla/5.0")]
    return o


def get(url):
    with opener().open(url, timeout=120) as r:
        # a session that expires mid-run sends every request to a login page, whose HTML would be saved as material
        # and then skipped by the next run as already there
        if not ON_VIRTUALE.match(r.geturl()):
            raise RuntimeError(f"Virtuale ha rimandato a {r.geturl().split('?')[0]}: sessione scaduta? "
                               "Rifai il login su Virtuale e rilancia")
        return r.geturl(), r.read()


def activities(page: str):
    """(section, type, id, name) in page order."""
    section = ""
    for m in ITEM.finditer(page):
        if m.group(1) is not None:
            section = html.unescape(m.group(1))
        else:
            # Moodle escapes the activity name twice in data-activityname: "&amp;amp;" for "&"
            yield section, m.group(2), m.group(3), html.unescape(html.unescape(m.group(4)))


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
    part = out.with_name(out.name + ".part")  # a write cut short (disk full) must not leave a file the rerun skips
    part.write_bytes(data)
    part.replace(out)
    print(f"OK {out} ({len(data) / 1e6:.1f} MB)", flush=True)


# --- MoodleSession from the browsers --------------------------------------------------------------------------

def _sbox() -> bytes:
    """The AES S-box, computed (multiplicative inverse in GF(2^8), then the affine map) instead of pasted."""
    out = []
    for x in range(256):
        inv = next((y for y in range(1, 256) if mul(x, y) == 1), 0)
        b = inv
        for k in range(1, 5):
            b ^= ((inv << k) | (inv >> (8 - k))) & 0xFF
        out.append(b ^ 0x63)
    return bytes(out)


def xt(b: int) -> int:
    return ((b << 1) ^ 0x1B) & 0xFF if b & 0x80 else b << 1


def mul(b: int, n: int) -> int:
    r = 0
    while n:
        if n & 1:
            r ^= b
        b, n = xt(b), n >> 1
    return r


SBOX = _sbox()
INV = bytes(SBOX.index(i) for i in range(256))


def aes128_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    """Plain AES-128-CBC decryption with PKCS#7 unpadding: only a few blocks per cookie, so no dependency needed."""
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rcon = 1
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = [SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = xt(rcon)
        w.append([a ^ b for a, b in zip(w[i - 4], t)])
    rk = [sum(w[4 * r:4 * r + 4], []) for r in range(11)]
    out, prev = b"", iv
    for k in range(0, len(data), 16):
        s = [a ^ b for a, b in zip(data[k:k + 16], rk[10])]
        for r in range(9, -1, -1):
            s = [s[(i - 4 * (i % 4)) % 16] for i in range(16)]  # inverse ShiftRows
            s = [INV[b] ^ c for b, c in zip(s, rk[r])]
            if r:  # inverse MixColumns
                s = sum(([mul(c[0], 14) ^ mul(c[1], 11) ^ mul(c[2], 13) ^ mul(c[3], 9),
                          mul(c[0], 9) ^ mul(c[1], 14) ^ mul(c[2], 11) ^ mul(c[3], 13),
                          mul(c[0], 13) ^ mul(c[1], 9) ^ mul(c[2], 14) ^ mul(c[3], 11),
                          mul(c[0], 11) ^ mul(c[1], 13) ^ mul(c[2], 9) ^ mul(c[3], 14)]
                         for c in (s[j:j + 4] for j in range(0, 16, 4))), [])
        out += bytes(a ^ b for a, b in zip(s, prev))
        prev = data[k:k + 16]
    return out[:-out[-1]] if out and 1 <= out[-1] <= 16 else out


def query(path: str, sql: str, *args) -> list:
    """Reads the database in place, read-only, nothing copied. mode=ro also sees the WAL, where Firefox keeps a fresh
    login until its next checkpoint; immutable=1 takes no lock but skips the WAL, for a database the browser locked."""
    def run(mode):
        return sqlite3.connect(f"file:{urllib.parse.quote(path)}?{mode}", uri=True, timeout=0).execute(sql, args).fetchall()
    try:
        return run("mode=ro")
    except sqlite3.OperationalError:
        return run("immutable=1")


@functools.cache  # asked only for a cookie that needs it: on macOS each lookup can show a Keychain prompt
def chrome_key(name: str) -> bytes | None:
    """The key that encrypts the cookies of one Chromium browser, from the system keyring."""
    if platform.system() == "Darwin":
        r = subprocess.run(["security", "find-generic-password", "-w", "-s", f"{name} Safe Storage"],
                           capture_output=True, text=True)
        password, rounds = r.stdout.strip(), 1003
    else:
        app = {"Chrome": "chrome", "Chromium": "chromium", "Brave": "brave", "Microsoft Edge": "chromium"}[name]
        try:
            r = subprocess.run(["secret-tool", "lookup", "application", app], capture_output=True, text=True)
            password = r.stdout.strip()
        except FileNotFoundError:
            password = ""
        rounds = 1
    return hashlib.pbkdf2_hmac("sha1", password.encode(), b"saltysalt", rounds, 16) if password else None


def chrome_cookies():
    """(last use, browser, value) of MoodleSession in every Chromium profile."""
    home = os.path.expanduser("~")
    if platform.system() == "Darwin":
        roots = [("Chrome", "Library/Application Support/Google/Chrome"), ("Chromium", "Library/Application Support/Chromium"),
                 ("Brave", "Library/Application Support/BraveSoftware/Brave-Browser"),
                 ("Microsoft Edge", "Library/Application Support/Microsoft Edge")]
    else:  # native, then Flatpak
        roots = [("Chrome", ".config/google-chrome"), ("Chromium", ".config/chromium"),
                 ("Brave", ".config/BraveSoftware/Brave-Browser"), ("Microsoft Edge", ".config/microsoft-edge"),
                 ("Chrome", ".var/app/com.google.Chrome/config/google-chrome"),
                 ("Chromium", ".var/app/org.chromium.Chromium/config/chromium"),
                 ("Brave", ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser"),
                 ("Microsoft Edge", ".var/app/com.microsoft.Edge/config/microsoft-edge")]
    for name, root in roots:
        for db in [d for p in ("Default", "Profile *") for c in ("Cookies", "Network/Cookies")
                   for d in glob.glob(os.path.join(home, root, p, c))]:
            try:
                version = int((query(db, "SELECT value FROM meta WHERE key='version'") or [[0]])[0][0])
                rows = query(db, "SELECT last_access_utc, value, encrypted_value FROM cookies "
                                 "WHERE host_key=? AND name='MoodleSession'", HOST)
            except sqlite3.Error:
                continue
            for last, plain, enc in rows:
                if plain:
                    value = plain
                elif enc[:3] in (b"v10", b"v11") and len(enc) % 16 == 3:  # whole AES blocks, or the row is damaged
                    # v10 on Linux without a keyring uses the fixed password "peanuts"
                    k = chrome_key(name) if enc[:3] == b"v11" or platform.system() == "Darwin" else \
                        hashlib.pbkdf2_hmac("sha1", b"peanuts", b"saltysalt", 1, 16)
                    if k is None:
                        continue
                    raw = aes128_cbc_decrypt(k, b" " * 16, enc[3:])
                    if version >= 24:  # since Chrome 130 the value is prefixed with SHA-256 of the host
                        if raw[:32] != hashlib.sha256(HOST.encode()).digest():  # wrong key, or not this cookie
                            continue
                        raw = raw[32:]
                    value = raw.decode("utf-8", "replace")
                else:
                    continue
                profile = os.path.relpath(db, os.path.join(home, root)).split(os.sep)[0]
                yield last / 1e6 - 11644473600, f"{name} ({profile})", value


def firefox_cookies():
    home = os.path.expanduser("~")
    roots = [".mozilla/firefox", ".config/mozilla/firefox",  # the second since Firefox 147
             ".var/app/org.mozilla.firefox/.mozilla/firefox", ".var/app/org.mozilla.firefox/config/mozilla/firefox",
             "snap/firefox/common/.mozilla/firefox",
             "Library/Application Support/Firefox/Profiles", "AppData/Roaming/Mozilla/Firefox/Profiles"]
    for db in (d for r in roots for d in glob.glob(os.path.join(home, r, "*", "cookies.sqlite"))):
        try:
            rows = query(db, "SELECT lastAccessed, value FROM moz_cookies WHERE host=? AND name='MoodleSession'", HOST)
        except sqlite3.Error:
            continue
        for last, value in rows:
            yield last / 1e6, f"Firefox ({os.path.basename(os.path.dirname(db))})", value


def course_page(url: str) -> str:
    """The course page; without MOODLE_SESSION, tries the browsers' cookies from the most recently used."""
    def fetch():
        try:
            final, data = get(url)
        except RuntimeError:  # sent to the login page: this cookie is not valid
            return None
        page = data.decode("utf-8", "replace")
        # still on the course: an expired session ends on the login page, a redirect may leave Virtuale
        return page if final.startswith(COURSE) and "data-sectionname" in page else None

    if not url.startswith(COURSE):
        sys.exit(f"ERRORE: {url} non è la pagina di un corso di Virtuale: il link deve iniziare con {COURSE}")
    if COOKIE["value"] and not SESSION_ID.fullmatch(COOKIE["value"]):  # an error would print it, so say nothing of it
        sys.exit("ERRORE: MOODLE_SESSION non è un cookie di Moodle: va copiato solo il valore, lettere e cifre.")
    if COOKIE["value"]:
        page = fetch()
        if page is None:
            sys.exit("ERRORE: la pagina del corso non si apre con MOODLE_SESSION: il cookie è scaduto o sbagliato. "
                     "Rifai il login su Virtuale e passa il nuovo valore, oppure togli la variabile per usare il browser.")
        return page
    # a value decrypted with the wrong key is garbage that would not even fit in an HTTP header: skip it
    found = sorted((c for c in [*chrome_cookies(), *firefox_cookies()] if SESSION_ID.fullmatch(c[2])),
                   reverse=True)
    for _, where, value in found:
        COOKIE["value"] = value
        page = fetch()
        if page is not None:
            print(f"Login di Virtuale preso da {where}", file=sys.stderr)
            return page
    COOKIE["value"] = ""
    sys.exit(f"ERRORE: nessun login valido su Virtuale nei browser ({len(found)} cookie provati). Apri "
             f"https://{HOST} in Chrome o Firefox, fai il login se serve, aspetta mezzo minuto (Chrome salva i cookie su disco "
             "ogni 30 secondi) e rilancia; in alternativa passa MOODLE_SESSION.")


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
            '<li class="activity url modtype_url" data-id="8"><div data-activityname="Repo &amp;amp; wiki">')
    assert list(activities(page)) == [("Slides & notes", "resource", "7", "M0 Intro"), ("Slides & notes", "url", "8", "Repo & wiki")]
    assert safe("Slides / Module 1") == "Slides - Module 1"
    folder = ('<a href="https://virtuale.unibo.it/pluginfile.php/9/mod_folder/content/0/sub/es%201.txt?forcedownload=1">'
              '<link href="/pluginfile.php/1/theme_boost_union/additionalresources/0/fa.css">'
              '<a href="http://127.0.0.1:8080/x?a=/pluginfile.php/9/mod_folder/content/0/y">')
    assert FOLDERFILE.findall(folder) == [
        ("https://virtuale.unibo.it/pluginfile.php/9/mod_folder/content/0/sub/es%201.txt?forcedownload=1", "sub/es%201.txt")]
    # FIPS-197 AES-128 example (one block, no padding to strip), then CBC with padding as Chrome uses it (openssl)
    k, sp = bytes(range(16)), b" " * 16
    assert aes128_cbc_decrypt(k, bytes(16), bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")) == \
        bytes.fromhex("00112233445566778899aabbccddeeff")
    assert aes128_cbc_decrypt(k, sp, bytes.fromhex("5b28b668342af17a666d907bb876a85c")) == b"test"
    assert aes128_cbc_decrypt(k, sp, bytes.fromhex(
        "599dba60e1d73f54c941d799b5d985c015520624158d6fca5dfb7d8d5d9813adabd0289acb4737e96eb338607bbd8e13")) == \
        b"MoodleSession-valore-di-prova-lungo-abc123"
    # the cookie goes only to Virtuale over https, not to a look-alike host nor to where a redirect points
    req = lambda url: MoodleCookie().https_request(urllib.request.Request(url)).has_header("Cookie")
    assert req(f"https://{HOST}/pluginfile.php/1") and not req(f"https://{HOST}.example.com/") \
        and not req("https://drive.google.com/x")
    # an expired session ends on a login page, on Virtuale or off it: that HTML is not course material
    assert ON_VIRTUALE.match(f"https://{HOST}/pluginfile.php/1/a.pdf") and not ON_VIRTUALE.match(f"https://{HOST}/login/index.php") \
        and not ON_VIRTUALE.match("https://idp.unibo.it/adfs/ls/") and not ON_VIRTUALE.match(f"https://{HOST}.example.com/")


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
