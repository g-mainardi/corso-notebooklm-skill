# corso-notebooklm

Skill per Claude Code che porta un corso universitario su NotebookLM. Parte dalla pagina del corso su Virtuale (Moodle UniBo) e dalle registrazioni video delle lezioni e arriva a un notebook con:
- il materiale ufficiale dell'edizione su cui si sostiene l'esame;
- una fonte per ogni lezione, con la trascrizione già corretta e un'intestazione che indica docente, argomento, slide di riferimento e chi è chi.

## Cosa fa

1. **Materiale.** Scarica il materiale da Virtuale usando il login che hai già nel browser. Quando esistono, preferisce i sorgenti ai PDF: slide Hugo e pagine wiki convertite in Markdown.
2. **Audio.** Estrae l'audio dai video senza ricodificarlo e alza il volume delle registrazioni troppo basse.
3. **Trascrizione.** Trascrive con Whisper large-v3 in modalità batched, sulla GPU del PC o su Colab.
4. **Controllo.** Verifica che le trascrizioni siano complete: nessun file mancante, nessun buco, nessuna frase ripetuta in loop.
5. **Correzioni.** Corregge solo i nomi e i termini trascritti male di cui è sicura e aggiunge le intestazioni.
6. **Caricamento.** Carica tutto nel notebook e lo verifica con una domanda di prova.

## Cosa serve passare

- Il link del corso su Virtuale (`https://virtuale.unibo.it/course/view.php?id=…`). Incolla solo un link di cui ti fidi, copiato dalla barra degli indirizzi mentre sei sulla pagina del corso: il link finisce in comandi della shell, e un testo preparato apposta può eseguire comandi sul tuo PC.
- Il login su Virtuale in Chrome o Firefox, fatto da poco: lo script prende da lì il cookie di sessione, senza copiarlo da nessuna parte. La sessione scade, quindi prima di cominciare apri Virtuale nel browser, rifai il login se te lo chiede e aspetta mezzo minuto (Chrome salva i cookie su disco ogni 30 secondi). Su Windows con Chrome, o se preferisci, puoi passare a mano il cookie `MoodleSession` (F12 → Applicazione/Archiviazione → Cookie → `virtuale.unibo.it`): dà accesso a Virtuale con il tuo account, quindi trattalo come una password.
- L'anno accademico con cui sostieni l'esame.
- Il notebook NotebookLM, esistente o da creare.
- La cartella con i video delle lezioni e, se c'è, il loro elenco.
- Se trascrivere sulla GPU del PC o su Colab. Per Colab devi collegare tu una GPU dal notebook (Runtime → Cambia tipo di runtime) ed eseguire la cella che monta Google Drive, dove finiscono le trascrizioni. Dopo l'upload puoi sospendere il PC.
- Con Colab, la cartella di Drive per le trascrizioni. Di solito va bene quella proposta.
- Se bloccare la sospensione automatica mentre il PC lavora. Chiudere lo schermo sospende comunque.

Prompt di esempio:

> Crea un notebook NotebookLM per il corso https://virtuale.unibo.it/course/view.php?id=XXXXX. Devo sostenere l'esame con le modalità dell'A.A. 2024/2025: usa solo il materiale di quell'anno. I video delle lezioni sono in `recordings_video/` e l'elenco è in `recordings_list.txt`.

## Requisiti

- ffmpeg, `html2text`, `pdftotext` (poppler).
- Whisper large-v3 con faster-whisper nel venv `~/.local/share/whisper-venv` (skill trascrivi-audio) e una GPU NVIDIA. In alternativa il server MCP di Colab e rclone con un remote di Google Drive (`rclone config create gdrive drive scope=drive.readonly >/dev/null`).
- Il server MCP di NotebookLM (`notebooklm-mcp-cli`) con login fatto (`nlm login`).

## Installazione

Dall'ultima release, che contiene solo la cartella della skill, senza test e file del repository:

```bash
curl -fLo /tmp/corso-notebooklm.zip https://github.com/g-mainardi/corso-notebooklm-skill/releases/latest/download/corso-notebooklm.zip
unzip -o /tmp/corso-notebooklm.zip -d ~/.claude/skills/
```

Oppure come plugin di Claude Code: `/plugin marketplace add g-mainardi/corso-notebooklm-skill`, poi `/plugin install corso-notebooklm@corso-notebooklm`.

Per lavorare sulla skill, dal clone del repository:

```bash
ln -s ~/corso-notebooklm-skill/skills/corso-notebooklm ~/.agents/skills/corso-notebooklm
ln -s ../../.agents/skills/corso-notebooklm ~/.claude/skills/corso-notebooklm
```

## Struttura

```
skills/corso-notebooklm/
├── SKILL.md                      # il procedimento passo per passo
├── references/
│   ├── colab.md                  # trascrivere su Colab e problemi già incontrati
│   └── corso-esempio.json        # configurazione reale (Distributed Systems 2024/25)
└── scripts/
    ├── virtuale.py               # elenca e scarica il materiale del corso
    ├── hugo2md.py                # slide Hugo/reveal.js -> Markdown
    ├── contenuto_pagina.py       # corpo di una pagina web/XWiki, da passare a html2text
    ├── estrai_audio.sh           # video -> .m4a (copia o normalizza)
    ├── trascrivi.sh              # trascrizione sulla GPU del PC
    ├── trascrivi_batch.py        # faster-whisper batched, riprende da dove si era fermato
    ├── colab_upload.py           # upload sul runtime Colab
    ├── colab_carica.sh           # comprime in Opus e carica le lezioni su Colab
    ├── colab_avvia.py            # gira su Colab: installa e avvia la coda dei worker
    ├── colab_pull.sh             # segue i processi e scarica le trascrizioni
    ├── controlla.py              # completezza delle trascrizioni
    ├── parole_sospette.py        # parole fuori dizionario, candidate alla correzione
    └── prepara_notebooklm.py     # correzioni + intestazioni dai dati di corso.json
```

Gli script Python con logica propria contengono un controllo `demo()` che parte a ogni esecuzione. L'hook `.githooks/pre-push` li lancia tutti, insieme a `tests/test_virtuale.py` e a shellcheck, prima di ogni push; la GitHub Action in `.github/workflows/test.yml` lancia lo stesso hook a ogni pull request e a ogni push su `main`.

`tests/test_virtuale.py` confronta le attività che `virtuale.py` legge con una regex con quelle trovate da un parser HTML, su pagine vere di Virtuale in `tests/pagine/`. Se il download sembra sbagliato, per esempio dopo un aggiornamento di Moodle, lancialo su una pagina del corso appena salvata: `python3 -I tests/test_virtuale.py PAGINA.html`. Per aggiungerla ai test riducila prima con `--riduci`, che tiene solo i tag della struttura e toglie testo, link e dati personali: il repository è pubblico.

## Contribuire

I titoli dei commit seguono [Conventional Commits](https://www.conventionalcommits.org/it/v1.0.0/): `tipo(ambito): descrizione`, con tipo tra `feat`, `fix`, `docs`, `test`, `ci`, `build`, `chore`, `refactor`, `perf`, `style` e `revert`, per esempio `fix(virtuale): …`. L'hook `.githooks/commit-msg` rifiuta un titolo che non li segue, e la CI applica lo stesso controllo a tutti i commit di ogni pull request, quindi saltare l'hook non basta. Gli hook di `.githooks/` si attivano una volta per clone con `git config core.hooksPath .githooks`, che `scripts/new-worktree.sh` lancia da sé, e valgono anche nei worktree.

I commit su `main` devono essere firmati: il ruleset rifiuta quelli senza una firma verificata. Il pulsante "Rebase and merge" di GitHub e `gh pr merge --rebase` ricreano i commit senza firma, quindi le pull request si uniscono in locale, sempre in fast-forward, mai con un commit di merge o uno squash, con `scripts/ff-merge.sh [N]` (senza numero prende la PR del branch corrente). Lo script fa il rebase del branch su `main`; se il branch ha un commit senza firma, li ricrea tutti firmati con la tua chiave, e gli autori restano. Se il rebase ha spostato il branch, fa il force push e si ferma: lo rilanci quando la CI è di nuovo verde. Altrimenti controlla la CI e fa `git push origin <branch>:main`, poi sposta su `main` le PR aperte che avevano il branch come base.

Il push su `main` passa solo se è esattamente la testa di una PR con la CI verde. Se la PR viene da un fork che non permette le modifiche dei maintainer, apri una PR tua con i commit firmati e chiudi l'originale.

Per pubblicare una versione basta un tag su un commit di `main`: `git fetch && git tag v1.0.0 origin/main && git push origin v1.0.0`. La GitHub Action in `.github/workflows/release.yml` rilancia i controlli di `.githooks/pre-push` e crea la release con allegato `corso-notebooklm.zip`, che contiene solo la cartella della skill.

Per lavorare su più branch insieme, per esempio con più sessioni di Claude Code in parallelo, ogni branch può avere la sua cartella come git worktree. `scripts/new-worktree.sh <branch>` crea `../corso-notebooklm-skill-<branch>` sul branch, preso in locale o da origin se esiste, altrimenti nuovo da `origin/main`. `scripts/remove-worktree.sh <branch>` toglie il worktree e cancella il branch in locale e su origin: chiede conferma se il branch ha commit che non sono in `main`, e si ferma se una PR aperta parte da lì o ci arriva. La skill installata con i link simbolici punta al clone principale, quindi in un worktree `/corso-notebooklm` gira nella versione del clone principale, non in quella del branch.
