"""Turn raw transcripts into NotebookLM sources: fix misheard names and terms, add a header per lecture
(course, lecturer, topic, slides, who's who) and give each file a readable name.

usage: python3 -I prepara_notebooklm.py CORSO.json TRANSCRIPTS_DIR OUT_DIR
The raw transcripts are left untouched. CORSO.json (see references/corso-esempio.json):
  corso       first header line: course, academic year, university
  chi_e_chi   who speaks in the recordings and their role
  docenti     {"KEY": "Name, role"} referenced by each lecture
  correzioni  [[regex, replacement], ...] applied in order; list only fixes checked in context
  lezioni     {"<transcript file name without .txt>": {"nome": output file name without .txt, "docente": KEY,
               "argomento": topic, "slide": names of the matching slide sources}}
Every transcript must have an entry in "lezioni", so a missing one fails loudly instead of being uploaded bare.
"""
import json
import re
import sys
from pathlib import Path

HEADER = """{corso}
Registrazione: {registrazione}
Docente: {docente}
Argomento (dedotto dalla trascrizione): {argomento}
Slide di riferimento (fonti di questo notebook): {slide}
Chi è chi: {chi_e_chi} Le domande e gli interventi degli studenti non sono separati dalla voce del docente.
Nota: trascrizione automatica (Whisper large-v3); [mm:ss] indica il minuto della registrazione. I nomi ricorrenti sono stati corretti; possono restare errori su termini tecnici e nomi propri.
----------------------------------------------------------------------

"""


def fix(text: str, rules: list) -> tuple[str, int]:
    n = 0
    for pattern, repl in rules:
        text, k = re.subn(pattern, repl, text)
        n += k
    return text, n


def build(cfg: dict, stem: str, body: str) -> tuple[str, str, int]:
    lez = cfg["lezioni"][stem]
    body, n = fix(body, cfg["correzioni"])
    head = HEADER.format(corso=cfg["corso"], registrazione=stem, docente=cfg["docenti"][lez["docente"]],
                         argomento=lez["argomento"], slide=lez.get("slide") or "nessuna", chi_e_chi=cfg["chi_e_chi"])
    return re.sub(r"[/\\]", "-", lez["nome"]) + ".txt", head + body, n


def build_all(cfg: dict, transcripts: dict[str, str]) -> list[tuple[str, str, int]]:
    """Every file in memory before writing any: a lesson missing from cfg, or two with the same output name, stops
    the script with nothing written."""
    out = [build(cfg, stem, body) for stem, body in transcripts.items()]
    names = [n.casefold() for n, _, _ in out]  # macOS file names ignore case
    if dup := sorted({n for n, _, _ in out if names.count(n.casefold()) > 1}):
        sys.exit(f"ERRORE: in corso.json più lezioni hanno lo stesso nome e una sovrascriverebbe l'altra: {dup}")
    return out


def demo() -> None:
    cfg = {"corso": "Corso X, A.A. 2024/2025", "chi_e_chi": "Mario Rossi insegna.", "docenti": {"R": "Mario Rossi"},
           "correzioni": [[r"\bRosi\b", "Rossi"], [r"(?i)\bpaxs\b", "Paxos"]],
           "lezioni": {"L1": {"nome": "Lezione 1 - Rossi - Consenso", "docente": "R", "argomento": "consenso"}}}
    name, text, n = build(cfg, "L1", "[00:00] Professor Rosi explains PAXS.\n")
    assert name == "Lezione 1 - Rossi - Consenso.txt" and n == 2
    assert text.endswith("[00:00] Professor Rossi explains Paxos.\n") and "Slide di riferimento (fonti di questo notebook): nessuna" in text
    # a "/" in the name (TCP/IP, I/O) is not a folder
    slash = dict(cfg, lezioni={"L1": dict(cfg["lezioni"]["L1"], nome="Lezione 1 - TCP/IP")})
    assert build_all(slash, {"L1": ""})[0][0] == "Lezione 1 - TCP-IP.txt"
    # two lessons with the same output name: one would overwrite the other, so nothing is written
    twice = dict(cfg, lezioni={"L1": cfg["lezioni"]["L1"], "L2": dict(cfg["lezioni"]["L1"], nome="lezione 1 - rossi - consenso")})
    try:
        build_all(twice, {"L1": "", "L2": ""})
    except SystemExit as e:
        assert "Lezione 1 - Rossi - Consenso" in str(e), e
    else:
        raise AssertionError("duplicate output names must stop the script")


if __name__ == "__main__":
    demo()
    cfg = json.loads(Path(sys.argv[1]).read_text())
    src, out = Path(sys.argv[2]), Path(sys.argv[3])
    files = build_all(cfg, {t.stem: t.read_text() for t in sorted(src.glob("*.txt"))})
    out.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, text, n in files:
        (out / name).write_text(text)
        total += n
        print(f"{n:3d} correzioni  {name}")
    print(f"{total} correzioni in tutto, file in {out}")
    # a lesson renamed in corso.json leaves its old file behind, and the upload loop would add it as a second source
    if old := sorted({p.name for p in out.glob("*.txt")} - {name for name, _, _ in files}):
        print(f"ATTENZIONE: in {out} ci sono file che questa configurazione non produce, toglili prima del caricamento: {old}")
