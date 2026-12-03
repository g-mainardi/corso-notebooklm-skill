# Trascrivere su Colab

Usa Colab quando il PC non ha una GPU NVIDIA o l'utente vuole tenerlo libero. Serve il server MCP di Colab. Le GPU sono garantite solo con Colab Pro, che consuma unità di calcolo mentre il runtime è connesso. Su una T4 due worker vanno a circa 14-16 volte il tempo reale ciascuno, quindi circa 30 volte in tutto: 115 ore di audio richiedono circa 4 ore. È più lenta di una GPU recente del PC.

Le trascrizioni vanno nella cartella di Google Drive scelta dall'utente, qui sotto `CARTELLA` (il percorso dentro Il mio Drive). Restano lì anche quando il runtime si chiude, e da lì le scarica rclone. Il PC serve solo per l'upload.

## Passi

1. **Runtime.** `create_runtime` del server MCP di solito fallisce con FAILED_PRECONDITION per ogni GPU, anche con unità di calcolo disponibili. Chiedi quindi all'utente di:
   1. aprire colab.research.google.com e creare un nuovo notebook;
   2. scegliere una GPU da Runtime → Cambia tipo di runtime (se la scelta non è disponibile, Colab ripiega su una T4, che va bene);
   3. connettersi;
   4. incollare nel notebook questa cella, con la cartella già scritta da te, ed eseguirla.

   ```python
   from google.colab import drive
   import glob, os, time
   drive.mount("/content/drive")
   D = "/content/drive/MyDrive/CARTELLA"
   os.makedirs(D, exist_ok=True)
   while True:
       logs = [open(f).read() for f in sorted(glob.glob("/content/log_w*.txt"))]
       print(time.strftime("%H:%M"), len(glob.glob(D + "/*.txt")), "trascrizioni su Drive", flush=True)
       if logs and all("FINE" in l for l in logs):
           print("FINITO"); break
       time.sleep(300)
   ```

   La cella chiede l'accesso a Drive e lo monta, poi resta in esecuzione fino alla fine e stampa l'avanzamento ogni 5 minuti. Serve anche a tenere vivo il runtime: Colab chiude dopo circa 90 minuti i runtime che considera inattivi, e il codice lanciato via API non conta come attività, solo quello del notebook nel browser.

   Il runtime compare poi in `list_runtimes`, con `connectionInfo.url` e `connectionInfo.token`. Il runtime è dell'utente: non eliminarlo con `delete_runtime` se non te lo chiede.
2. **Sessione.** `create_session` su quel runtime, per esempio con sessionId `whisper`.
3. **Upload.** Usa URL e token di `connectionInfo` solo come variabili d'ambiente e non scriverli in nessun file. Carica prima gli script, poi lancia l'upload dell'audio in background:

   ```bash
   export COLAB_URL=… COLAB_TOKEN=…
   python3 -I $S/colab_upload.py content $S/trascrivi_batch.py $S/colab_avvia.py
   bash $S/colab_carica.sh recordings_audio transcripts audio_colab    # in background
   ```

   `colab_carica.sh`:
   - salta le lezioni già trascritte in `transcripts/` e quelle già presenti su Colab, quindi si può rilanciare;
   - comprime ogni lezione in Opus 32k, 16 kHz mono, in `audio_colab/`: circa 15 MB per ora di lezione invece di 90. Whisper lavora comunque a 16 kHz mono, quindi non si perde nulla. Su una connessione domestica ogni file sale in circa 30 secondi;
   - carica due file alla volta, prima in `content/arrivo` e poi li sposta in `content/audio` solo quando sono completi;
   - se un file non sale dopo 3 tentativi, di solito per il token scaduto, si ferma con `UPLOAD INCOMPLETO` (vedi il passo 6);
   - alla fine crea `content/audio_finito`, che dice ai worker di fermarsi quando la coda è vuota, e stampa `UPLOAD FINITO`.

   A trascrizione finita `audio_colab/` si può cancellare.
4. **Avvio.** Subito dopo il primo `CARICATO`, con `execute_code`:

   ```python
   import subprocess
   r = subprocess.run(["python", "/content/colab_avvia.py", "--lang", "it", "--out", "/content/drive/MyDrive/CARTELLA"],
                      capture_output=True, text=True)
   print(r.stdout[-2000:], r.stderr[-2000:])
   ```

   `colab_avvia.py`:
   - si ferma con `Drive non montato` se la cella del passo 1 non ha montato Drive, invece di scrivere le trascrizioni sul disco del runtime;
   - installa faster-whisper e le librerie CUDA 12, perché Colab ha CUDA 13 e ctranslate2 senza di esse non trova `libcublas.so.12`;
   - avvia in background una coda con due worker e termina subito. Ogni worker prende il file più grande non ancora preso tra quelli arrivati, quindi la trascrizione parte mentre l'upload continua;
   - se la coda è già avviata non fa niente, quindi rilanciarlo dopo un timeout di `execute_code` è sicuro.
5. **Avanzamento e download.** Lancia in background, per esempio con Monitor:

   ```bash
   bash $S/colab_pull.sh transcripts 2 "content/drive/MyDrive/CARTELLA"
   ```

   - Lo script stampa le righe OK/ERRORE/FINE dei log, scarica ogni trascrizione appena è pronta e si chiude quando entrambi i worker hanno finito.
   - Controlla le prime righe dopo circa 3 minuti: gli errori di CUDA compaiono solo quando arriva al modello il primo pezzo di parlato vero.
   - Un Monitor scade dopo circa 30 minuti: riarmalo finché lo script non stampa `TUTTO FINITO`.
   - Per fermarlo usa TaskStop, non `pkill -f colab_pull.sh`: il pattern trova anche la shell che lancia il comando e la uccide.
6. **Token.** Il token vale circa un'ora: vedi `expireTime` in `list_runtimes`. Quando scade, `colab_carica.sh` si ferma con `UPLOAD INCOMPLETO` e `colab_pull.sh` lo segnala una volta sola. Rifai `list_runtimes`, ferma con TaskStop gli script ancora in esecuzione e rilanciali con il token nuovo: `colab_pull.sh` sempre, `colab_carica.sh` se non aveva stampato `UPLOAD FINITO`. Non tenere due copie dello stesso script, perché caricherebbero o scaricherebbero gli stessi file insieme.
7. **Sospendere il PC.** Dopo `UPLOAD FINITO` l'utente può sospendere il PC o chiudere il browser: le trascrizioni continuano ad andare su Drive. Per quanto tempo il runtime resta acceso dipende dal piano (`get_subscription`):
   - con Pro+ il codice continua fino a 24 ore anche con il browser chiuso, abbastanza per qualsiasi corso;
   - con Pro, quando il browser si disconnette, Colab chiude il runtime per inattività dopo circa 90 minuti (Google non pubblica il limite esatto). In quel tempo due worker trascrivono circa 45 ore di audio; per le lezioni rimaste serve un runtime nuovo.

   Dillo all'utente prima che sospenda il PC. Quando lo riapre, se il runtime è ancora in `list_runtimes` rinnova il token e rilancia `colab_pull.sh`, altrimenti segui la sezione qui sotto.
8. **Fine.** Fai `delete_session` e ricorda all'utente di:
   - fermare la cella del passo 1;
   - chiudere il runtime con Runtime → Disconnetti ed elimina runtime.

   Le trascrizioni restano anche nella cartella di Drive: se cancellarle lo decide l'utente.

## Se il runtime si chiude a metà

1. Scarica da Drive le trascrizioni pronte. Usa il remote di Drive dei prerequisiti al posto di `gdrive`; `--ignore-existing` lascia stare quelle già scaricate:

   ```bash
   rclone copy "gdrive:CARTELLA" transcripts --include "*.txt" --ignore-existing
   ```

2. Se mancano lezioni, chiedi all'utente un runtime nuovo e rifai i passi dal primo. `colab_carica.sh` ricarica solo le lezioni senza trascrizione, usando l'audio già compresso.

## Problemi già incontrati

| Sintomo | Causa e rimedio |
|---|---|
| Il runtime sparisce da `list_runtimes` dopo 90-100 minuti | Colab lo ha chiuso per inattività. Con il browser aperto serve la cella del passo 1; con Colab Pro succede anche a PC sospeso (passo 7). |
| `colab_avvia.py` dice `Drive non montato` | La cella del passo 1 non è stata eseguita, oppure l'utente non ha dato l'accesso a Drive. |
| rclone: `didn't find section in config file` | Manca il remote di Drive: vedi i prerequisiti della skill. |
| Upload lentissimo, minuti per file | Audio non compresso, oppure upload in parallelo con l'installazione di `colab_avvia.py`. Usa `colab_carica.sh`, che comprime. |
| `execute_code` va in timeout | Le chiamate con attese lunghe (oltre 60-90 s circa) scadono lato client, ma il codice continua a girare. Tieni le chiamate brevi e segui l'avanzamento con `colab_pull.sh`. |
| `open() got an unexpected keyword argument 'metadata_errors'` | Le versioni recenti di PyAV non sono compatibili con faster-whisper 1.2.1. `trascrivi_batch.py` decodifica già l'audio con ffmpeg. |
| `libcublas.so.12 is not found` | Mancano le librerie CUDA 12: `colab_avvia.py` le installa e imposta `LD_LIBRARY_PATH`. Un test con un tono sintetico non lo rivela, perché il filtro VAD non trova parlato e il modello non parte: prova sempre su parlato vero. |
| curl risponde 401/403, oppure `UPLOAD INCOMPLETO` | Il token è scaduto: vedi il passo 6. |
| `CUDA out of memory` | Lancia `colab_avvia.py` con `--batch` più basso: 8 va bene su una T4 da 15 GB con due worker. |
