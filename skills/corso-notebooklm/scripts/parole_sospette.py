"""Find the words Whisper most likely got wrong: words missing from a dictionary, most frequent first.

usage: python3 -I parole_sospette.py TRANSCRIPTS_DIR [--dizionario FILE] [--min 1] [--max 400]
Misheard names and terms show up here ("Micini" for Omicini, "Baxos" for Paxos); real technical words too
(middleware, blockchain), so read each candidate in context (grep -o ".{0,60}WORD.{0,40}") before fixing it.
Default dictionary: /usr/share/dict/words, which is English; for lectures in Italian pass an Italian word list
(e.g. /usr/share/hunspell/it_IT.dic) or the candidates will be mostly ordinary Italian words.
A hunspell .dic holds only stems (the inflections come from its .aff rules), so when it has a .aff next to it and
the hunspell command exists, the words are checked with "hunspell -l" instead of being looked up in the file.
"""
import argparse
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("dir")
p.add_argument("--dizionario", default="/usr/share/dict/words")
p.add_argument("--min", type=int, default=1, help="lowest count to show")
p.add_argument("--max", type=int, default=400, help="how many candidates to show")
a = p.parse_args()

count = Counter()
for f in Path(a.dir).glob("*.txt"):
    text = re.sub(r"^\[\d+:\d\d\] ?", "", f.read_text(), flags=re.M)
    count.update(re.findall(r"[^\W\d_]{3,}", text))
dic = Path(a.dizionario)
if dic.suffix == ".dic" and dic.with_suffix(".aff").exists() and shutil.which("hunspell"):
    words = "\n".join(count) + "\n"
    unknown = set(subprocess.run(["hunspell", "-d", str(dic.with_suffix("")), "-l"], input=words,
                                 capture_output=True, text=True, check=True).stdout.split())
    count = Counter({w: n for w, n in count.items() if w in unknown})
else:
    known = {w.split("/")[0].strip().lower() for w in open(dic, encoding="utf-8", errors="ignore")}
    count = Counter({w: n for w, n in count.items() if w.lower() not in known})
print(" ".join(f"{w}:{n}" for w, n in count.most_common(a.max) if n >= a.min))
