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
Chromium, Brave, Edge and Firefox profile is searched, the candidates are tried from the most recently used and
the first one that opens the course page wins. Chrome cookies are decrypted with the key in the system keyring
(GNOME keyring/KWallet through secret-tool on Linux, the Keychain on macOS, which may ask for permission); on
Windows Chrome encrypts them so that only Chrome can read them, so there use Firefox or MOODLE_SESSION.
The cookie gives the same access as the user's session: it is kept in memory only, never printed or written.
"""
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
COOKIE = {"value": os.environ.get("MOODLE_SESSION", "")}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def opener(follow=True):
    handlers = [] if follow else [NoRedirect]
    o = urllib.request.build_opener(*handlers)
    o.addheaders = [("Cookie", f"MoodleSession={COOKIE['value']}"), ("User-Agent", "Mozilla/5.0")]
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
    out.write_bytes(data)
    print(f"OK {out} ({len(data) / 1e6:.1f} MB)", flush=True)


# --- MoodleSession from the browsers --------------------------------------------------------------------------

def _sbox() -> bytes:
    """The AES S-box, computed (multiplicative inverse in GF(2^8), then the affine map) instead of pasted."""
    out = []
    for x in range(256):
        inv = next((y for y in range(1, 256) if _gmul(x, y) == 1), 0)
        b = inv
        for k in range(1, 5):
            b ^= ((inv << k) | (inv >> (8 - k))) & 0xFF
        out.append(b ^ 0x63)
    return bytes(out)


def _gmul(a: int, b: int) -> int:
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = ((a << 1) ^ 0x11B) if a & 0x80 else a << 1
        b >>= 1
    return r


SBOX = _sbox()
INV = bytes(SBOX.index(i) for i in range(256))


def xt(b: int) -> int:
    return ((b << 1) ^ 0x1B) & 0xFF if b & 0x80 else b << 1


def mul(b: int, n: int) -> int:
    r = 0
    while n:
        if n & 1:
            r ^= b
        b, n = xt(b), n >> 1
    return r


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


def open_db(path: str) -> sqlite3.Connection:
    """Read-only and without locks, so it works while the browser is open; nothing is copied."""
    return sqlite3.connect(f"file:{urllib.parse.quote(path)}?immutable=1", uri=True)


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
        roots = {"Chrome": "Library/Application Support/Google/Chrome", "Chromium": "Library/Application Support/Chromium",
                 "Brave": "Library/Application Support/BraveSoftware/Brave-Browser",
                 "Microsoft Edge": "Library/Application Support/Microsoft Edge"}
    else:
        roots = {"Chrome": ".config/google-chrome", "Chromium": ".config/chromium",
                 "Brave": ".config/BraveSoftware/Brave-Browser", "Microsoft Edge": ".config/microsoft-edge"}
    for name, root in roots.items():
        dbs = [d for p in ("Default", "Profile *") for c in ("Cookies", "Network/Cookies")
               for d in glob.glob(os.path.join(home, root, p, c))]
        if not dbs:
            continue
        key = chrome_key(name)
        for db in dbs:
            try:
                c = open_db(db)
                version = int((c.execute("SELECT value FROM meta WHERE key='version'").fetchone() or [0])[0])
                rows = c.execute("SELECT last_access_utc, value, encrypted_value FROM cookies "
                                 "WHERE host_key=? AND name='MoodleSession'", (HOST,)).fetchall()
            except sqlite3.Error:
                continue
            for last, plain, enc in rows:
                if plain:
                    value = plain
                elif enc[:3] in (b"v10", b"v11"):
                    # v10 on Linux without a keyring uses the fixed password "peanuts"
                    k = key if enc[:3] == b"v11" or platform.system() == "Darwin" else \
                        hashlib.pbkdf2_hmac("sha1", b"peanuts", b"saltysalt", 1, 16)
                    if k is None:
                        continue
                    raw = aes128_cbc_decrypt(k, b" " * 16, enc[3:])
                    if version >= 24:  # since Chrome 130 the value is prefixed with SHA-256 of the host
                        raw = raw[32:]
                    value = raw.decode("utf-8", "replace")
                else:
                    continue
                yield last / 1e6 - 11644473600, f"{name} ({os.path.basename(os.path.dirname(db))})", value


def firefox_cookies():
    home = os.path.expanduser("~")
    roots = [".mozilla/firefox", "snap/firefox/common/.mozilla/firefox", ".var/app/org.mozilla.firefox/.mozilla/firefox",
             "Library/Application Support/Firefox/Profiles", "AppData/Roaming/Mozilla/Firefox/Profiles"]
    for db in (d for r in roots for d in glob.glob(os.path.join(home, r, "*", "cookies.sqlite"))):
        try:
            rows = open_db(db).execute("SELECT lastAccessed, value FROM moz_cookies WHERE host=? AND "
                                       "name='MoodleSession'", (HOST,)).fetchall()
        except sqlite3.Error:
            continue
        for last, value in rows:
            yield last / 1e6, f"Firefox ({os.path.basename(os.path.dirname(db))})", value


def course_page(url: str) -> str:
    """The course page; without MOODLE_SESSION, tries the browsers' cookies from the most recently used."""
    def fetch():
        final, data = get(url)
        page = data.decode("utf-8", "replace")
        return page if "/login/" not in final and "data-sectionname" in page else None

    if COOKIE["value"]:
        page = fetch()
        if page is None:
            sys.exit("ERRORE: la pagina del corso non si apre con MOODLE_SESSION: il cookie è scaduto o sbagliato. "
                     "Rifai il login su Virtuale e passa il nuovo valore, oppure togli la variabile per usare il browser.")
        return page
    found = sorted([*chrome_cookies(), *firefox_cookies()], reverse=True)
    for _, where, value in found:
        COOKIE["value"] = value
        page = fetch()
        if page is not None:
            print(f"Login di Virtuale preso da {where}", file=sys.stderr)
            return page
    COOKIE["value"] = ""
    sys.exit(f"ERRORE: nessun login valido su Virtuale nei browser ({len(found)} cookie provati). Apri "
             f"https://{HOST} in Chrome o Firefox, fai il login se serve, aspetta una ventina di secondi (il browser salva i cookie su disco "
             "con un po' di ritardo) e rilancia; in alternativa passa MOODLE_SESSION.")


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
