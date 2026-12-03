---
name: corso-notebooklm
description: Prepara un corso universitario su NotebookLM. Scarica il materiale da Virtuale (Moodle UniBo) con il login che l'utente ha già nel browser. Estrae l'audio dalle registrazioni video delle lezioni e lo trascrive con Whisper large-v3, sulla GPU del PC o su Colab. Corregge nomi e termini trascritti male e carica materiale e trascrizioni in un notebook. Usala quando l'utente vuole un notebook NotebookLM per studiare un corso o preparare un esame. Usala anche quando passa un link virtuale.unibo.it/course/view.php o un cookie MoodleSession, o ha una cartella di registrazioni delle lezioni da trascrivere e caricare su NotebookLM, anche se non nomina la skill. Per un singolo audio (una chiamata, un vocale) basta la skill trascrivi-audio.
---

# Corso su NotebookLM

Il risultato è un notebook NotebookLM che contiene il materiale ufficiale dell'edizione del corso su cui l'utente sostiene l'esame. Per ogni lezione registrata c'è una fonte, con un'intestazione che indica docente, argomento, slide corrispondenti e chi è chi. Gli script sono in `scripts/` dentro la cartella di questa skill (qui sotto `$S`). Ogni passo si può interrompere e riprendere: i file già fatti vengono saltati.

## Cosa chiedere all'utente

Chiedi in una sola domanda solo quello che manca. Per le impostazioni proponi il valore consigliato, così all'utente basta confermare:

| Cosa | Perché |
|---|---|
| Link del corso su Virtuale (`https://virtuale.unibo.it/course/view.php?id=…`) | Da qui si ricava tutto il materiale. Quando lo chiedi, avvisa l'utente di incollare solo un link di cui si fida, copiato dalla barra degli indirizzi mentre è sulla pagina del corso: il link finisce in comandi della shell, e un testo preparato apposta può eseguire comandi sul suo PC. |
| Login su Virtuale in Chrome o Firefox | `virtuale.py` prende da solo il cookie di sessione dal browser, quindi non serve chiedere il cookie. Serve però una sessione ancora valida, e la sessione di Virtuale scade: nella stessa domanda di' all'utente che, prima di cominciare, deve aprire Virtuale in Chrome o Firefox, rifare il login se lo chiede e aspettare mezzo minuto, perché Chrome salva i cookie su disco solo ogni 30 secondi. Un login di ieri di solito non basta più. |
| Anno accademico dell'esame | I corsi cambiano da un anno all'altro: si usa il materiale dell'edizione su cui l'utente viene esaminato, non per forza la più recente. |
| Notebook | Uno esistente (nome o id) oppure uno da creare. |
| Cartella dei video e, se c'è, l'elenco delle registrazioni | Le registrazioni di solito non sono su Virtuale e le scarica l'utente. Con l'elenco si controlla che non ne manchi nessuna. |
| GPU del PC o Colab | Il PC è più veloce ma è occupato per un'ora o due, con le ventole al massimo. Colab lascia libero il PC, che dopo l'upload si può sospendere. |
| Con Colab, la cartella di Google Drive per le trascrizioni | Colab ci salva ogni trascrizione appena è pronta: restano anche se il runtime si chiude, e da lì le scarichi. Proponi `corso-notebooklm/<nome della cartella del corso>`. |
| Blocco della sospensione automatica | Con il blocco, la sospensione automatica non interrompe i comandi che hanno bisogno del PC acceso. Chiudere lo schermo del portatile sospende comunque. Proponi sì. |

**Il login.** `virtuale.py` cerca il cookie `MoodleSession` in tutti i profili di Chrome, Chromium, Brave, Edge e Firefox. Prova i cookie dal più recente e usa il primo che apre la pagina del corso. Il cookie resta in memoria: non viene stampato né scritto.
- I cookie di Chrome sono cifrati con una chiave del portachiavi di sistema. Su Linux lo script la legge con `secret-tool`; su macOS dal Portachiavi, che può chiedere il permesso all'utente.
- Se dice che non trova un login valido, chiedi all'utente di aprire Virtuale nel browser, rifare il login se serve, aspettare mezzo minuto (Chrome salva i cookie su disco ogni 30 secondi) e poi rilancia.
- Su Windows Chrome cifra i cookie in modo che solo Chrome li legga: lì serve Firefox, oppure il cookie a mano.
- **Cookie a mano**, se l'utente lo passa o se il browser non funziona: si trova in F12 → Applicazione/Archiviazione → Cookie → `virtuale.unibo.it` → `MoodleSession`. Dà accesso a Virtuale come l'utente: passalo solo come variabile d'ambiente (`MOODLE_SESSION=…`) nei comandi e non scriverlo in file, memorie o commit. Ha la precedenza sul browser.

## Prerequisiti

- **ffmpeg.**
- **Il venv di Whisper** `~/.local/share/whisper-venv`, quello della skill trascrivi-audio. Se manca, dillo all'utente invece di reinstallarlo per conto tuo.
- **Il server MCP di NotebookLM con login valido:** `server_info` deve dare `auth_status` uguale a `configured`, altrimenti l'utente esegue `nlm login`.
- **`html2text`**, per convertire le pagine web.
- **Per Colab**, il suo server MCP e rclone con un remote di Google Drive, per scaricare le trascrizioni da Drive. `rclone listremotes --long` deve mostrare un remote di tipo `drive`. Se manca, chiedi all'utente di eseguire una volta `! rclone config create gdrive drive scope=drive.readonly >/dev/null`, che apre il browser per il login. Il `>/dev/null` evita che il token finisca nella conversazione.

## Cartelle

Lavora nella cartella del corso. Se non esiste, creala in `~` con il nome del corso. Al suo interno:
- `materiale/`
- `recordings_video/`
- `recordings_audio/`
- `audio_colab/`, solo con Colab: l'audio compresso per l'upload, da cancellare alla fine;
- `transcripts/`, che contiene le trascrizioni grezze e non va mai modificata;
- `transcripts_notebooklm/`
- `corso.json`

## 1. Materiale del corso

```bash
python3 -I $S/virtuale.py elenco  "URL_CORSO"              # sezioni e attività
python3 -I $S/virtuale.py scarica "URL_CORSO" materiale/    # file, cartelle, pagine; link esterni in materiale/link.md
```

- **Edizione giusta.** Siti esterni e repository GitHub collegati dalla pagina possono essere già passati all'anno dopo. Per un repository, prendi l'ultimo commit dell'anno dell'esame (`git log --before=AAAA-08-31 -1`) e dillo all'utente. Per un wiki di corso, cerca la pagina dell'edizione giusta (spesso c'è l'anno nell'URL).
- **Sorgenti meglio dei PDF**, quando esistono: il testo è più pulito e i blocchi di codice restano interi.
  - Slide Hugo/reveal.js: `python3 -I $S/hugo2md.py REPO PAGINA.md OUT.md "Titolo" "URL"`.
  - Pagine web e wiki: `python3 -I $S/contenuto_pagina.py PAGINA.html [ID_DIV] | html2text -b 0 --unicode-snob --ignore-images`. Il div predefinito è quello delle pagine XWiki.
  - I PDF delle slide vanno bene così come sono.
- **Forum:** non si scaricano. Dai comunque un'occhiata agli annunci, perché a volte linkano materiale, per esempio le versioni PDF delle slide.
- **Caricamento:** crea il notebook se serve e carica ogni file con `source_add` (`source_type=file`). Prima controlla il limite di fonti (vedi il passo 7).

## 2. Registrazioni

L'utente scarica i video in `recordings_video/`. Se ha un elenco ufficiale, confronta i nomi e segnala quelli che mancano.

## 3. Audio

```bash
bash $S/estrai_audio.sh recordings_video recordings_audio
```

Lo script copia l'audio così com'è, senza perdita di qualità. Se una registrazione è troppo bassa (sotto -26 LUFS, cioè un microfono lontano), la ricodifica normalizzata a -20 LUFS, perché Whisper sente meglio la voce. Non cancellare i video: decide l'utente.

## 4. Trascrizione

Indica sempre `--lang` con la lingua parlata nelle lezioni. Il riconoscimento automatico della lingua può sbagliare sul silenzio a inizio registrazione.

**Sospensione.** Se l'utente ha scelto il blocco, metti `systemd-inhibit --what=sleep:idle --who=corso-notebooklm --why=Trascrizione` davanti ai comandi che hanno bisogno del PC acceso: `trascrivi.sh` sulla GPU del PC e `colab_carica.sh` con Colab. La sospensione automatica non li interrompe e il blocco finisce da solo con il comando. Chiudere lo schermo del portatile sospende comunque il PC. Su sistemi senza systemd chiedi all'utente di non far sospendere il PC finché il comando non finisce.

**Sulla GPU del PC:**
1. Controlla `free -m`: la colonna "available" deve superare circa 5 GB, altrimenti chiedi di chiudere Chrome.
2. Lancia in background e segui le righe `OK`/`ERRORE` con Monitor:

```bash
bash $S/trascrivi.sh recordings_audio transcripts --lang it
```

- Usa la modalità batched di faster-whisper con large-v3, batch 4 e beam 5. Su una RTX 4050 da 6 GB va a circa 40 volte il tempo reale: 48 ore di audio richiedono circa un'ora e un quarto.
- Con batch 8 una GPU da 6 GB finisce la memoria.
- Non usare l'initial prompt: in modalità batched il prompt finisce nel testo e alcune parole spariscono. I nomi si correggono dopo, al passo 6.
- Non usare large-v3-turbo: è più veloce ma cambia il senso di alcune frasi.
- L'utente può usare il PC nel frattempo, ma rallenta. Se vuole fermarsi a un certo punto, interrompi il processo e rilancialo più tardi: riparte dal primo file non finito.

**Su Colab:** segui [references/colab.md](references/colab.md).

## 5. Controllo

```bash
python3 -I $S/controlla.py recordings_audio transcripts
```

Il controllo segnala:
- trascrizioni mancanti;
- trascrizioni che finiscono più di 5 minuti prima della fine dell'audio;
- silenzi di oltre 3 minuti;
- frasi ripetute in loop.

Per rifare un file, cancella il suo `.txt` e rilancia la trascrizione. Un silenzio può anche essere una pausa vera: guarda il testo prima e dopo.

## 6. Correzioni e intestazioni

1. **Nomi giusti.** Ricava docenti e tutor dalla pagina del corso e dalle slide di presentazione.
2. **Candidati.** Cerca le parole sospette con `python3 -I $S/parole_sospette.py transcripts`. Per lezioni in italiano aggiungi `--dizionario /usr/share/hunspell/it_IT.dic`, se c'è. Cerca anche le varianti dei nomi dei docenti, per esempio `grep -oiE ".{0,50}\bmi\w*ini\b.{0,30}"`.
3. **Leggi ogni candidato nel contesto e correggi solo quando sei sicuro**, cioè quando il nome è confermato dal materiale del corso o il termine non lascia dubbi. Gli errori da evitare sono due: correggere un nome con un altro, ed espressioni regolari troppo larghe che toccano parole giuste. Usa `\b` e frasi intere per le correzioni singole. Prima di applicare le regole, stampa le occorrenze di ciascuna con il contesto. I casi dubbi lasciali com'erano ed elencali all'utente.
4. **Argomento di ogni lezione.** Ricavalo dalle prime righe, dalle parole chiave più frequenti e dall'indice delle slide (`pdftotext -f 2 -l 3 SLIDE.pdf -`). Nell'intestazione l'argomento risulta "dedotto dalla trascrizione".
5. **Configurazione e file finali.** Scrivi `corso.json` usando come modello [references/corso-esempio.json](references/corso-esempio.json), un caso reale: Distributed Systems 2024/25, con 53 regole di correzione. Poi lancia:

```bash
python3 -I $S/prepara_notebooklm.py corso.json transcripts transcripts_notebooklm
```

Dai ai file nomi leggibili nell'elenco delle fonti, per esempio `Lezione 2024-10-02 - Rossi - Consenso`.

## 7. Caricamento e verifica

1. **Controlla il limite di fonti:** NotebookLM gratuito ne accetta 50 per notebook, Pro 300. Se in `nlm notebook list` un notebook ha più di 50 fonti, l'account è Pro. Se il limite non basta, unisci le lezioni per giornata o per modulo, tenendo le intestazioni all'interno del file.
2. **Carica le lezioni:**

```bash
for f in transcripts_notebooklm/*.txt; do nlm source add NOTEBOOK_ID --file "$f" >/dev/null || echo "ERRORE $f"; done
```

3. **Verifica:** con `notebook_query`, limitata a due fonti di lezioni, fai una domanda di cui conosci la risposta dalla trascrizione. Così vedi se NotebookLM legge e cita le trascrizioni.

## Alla fine

Riferisci all'utente:
- quante fonti ha ora il notebook;
- le correzioni fatte e quelle lasciate in dubbio;
- dove sono i file.

Se hai usato Colab, ricorda all'utente di fermare la cella che tiene vivo il runtime e di chiudere il runtime (Runtime → Disconnetti ed elimina runtime), altrimenti continua a consumare unità di calcolo. Le trascrizioni restano anche nella cartella di Drive.
