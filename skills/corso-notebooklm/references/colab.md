# Trascrivere su Colab

Usa Colab quando il PC non ha una GPU NVIDIA o l'utente vuole tenerlo libero. Serve il server MCP di Colab. Le GPU sono garantite solo con Colab Pro, che consuma unità di calcolo mentre il runtime è connesso. Su una T4 due worker vanno a circa 14-16 volte il tempo reale ciascuno, quindi circa 30 volte in tutto: 115 ore di audio richiedono circa 4 ore. È più lenta di una GPU recente del PC.

## Passi

1. **Runtime.** `create_runtime` del server MCP di solito fallisce con FAILED_PRECONDITION per ogni GPU, anche con unità di calcolo disponibili. Chiedi quindi all'utente di:
   1. aprire colab.research.google.com e creare un nuovo notebook;
   2. scegliere una GPU da Runtime → Cambia tipo di runtime (se la scelta non è disponibile, Colab ripiega su una T4, che va bene);
   3. connettersi.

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
   - alla fine crea `content/audio_finito`, che dice ai worker di fermarsi quando la coda è vuota.

   A trascrizione finita `audio_colab/` si può cancellare.
4. **Avvio.** Subito dopo il primo `CARICATO`, con `execute_code`:

   ```python
   import subprocess
   r = subprocess.run(["python", "/content/colab_avvia.py", "--lang", "it"], capture_output=True, text=True)
   print(r.stdout[-2000:], r.stderr[-2000:])
   ```

   `colab_avvia.py`:
   - installa faster-whisper e le librerie CUDA 12, perché Colab ha CUDA 13 e ctranslate2 senza di esse non trova `libcublas.so.12`;
   - avvia in background una coda con due worker e termina subito. Ogni worker prende il file più grande non ancora preso tra quelli arrivati, quindi la trascrizione parte mentre l'upload continua.
5. **Tenere vivo il runtime.** Colab chiude dopo circa 90 minuti i runtime che considera inattivi. Il codice lanciato via API non conta come attività: conta solo quello che succede nel notebook del browser. Chiedi all'utente di incollare questa cella nel notebook e di eseguirla. Resta in esecuzione fino alla fine e stampa l'avanzamento ogni 5 minuti:

   ```python
   import glob, time
   while True:
       logs = [open(f).read() for f in sorted(glob.glob("/content/log_w*.txt"))]
       print(time.strftime("%H:%M"), len(glob.glob("/content/transcripts/*.txt")), "trascrizioni pronte", flush=True)
       if logs and all("FINE" in l for l in logs):
           print("FINITO"); break
       time.sleep(300)
   ```

   Anche il PC deve restare acceso, perché upload e download partono da lì: vedi il passo 4 della skill per bloccare la sospensione.
6. **Avanzamento e download.** Lancia in background, per esempio con Monitor:

   ```bash
   bash $S/colab_pull.sh transcripts 2
   ```

   - Lo script stampa le righe OK/ERRORE/FINE dei log, scarica ogni trascrizione appena è pronta e si chiude quando entrambi i worker hanno finito.
   - Controlla le prime righe dopo circa 3 minuti: gli errori di CUDA compaiono solo quando arriva al modello il primo pezzo di parlato vero.
   - Un Monitor scade dopo circa 30 minuti: riarmalo finché lo script non stampa `TUTTO FINITO`.
   - Per fermarlo usa TaskStop, non `pkill -f colab_pull.sh`: il pattern trova anche la shell che lancia il comando e la uccide.
7. **Token.** Il token vale circa un'ora: vedi `expireTime` in `list_runtimes`. Poco prima della scadenza rifai `list_runtimes` e rilancia con il token nuovo sia `colab_pull.sh` sia, se non ha finito, `colab_carica.sh`. Quando il token scade, `colab_pull.sh` lo segnala una volta sola.
8. **Fine.** Fai `delete_session` e ricorda all'utente di:
   - fermare la cella del passo 5;
   - chiudere il runtime con Runtime → Disconnetti ed elimina runtime.

## Se il runtime si chiude a metà

Le trascrizioni già scaricate sono al sicuro in `transcripts/`. Chiedi all'utente un runtime nuovo e rifai i passi dal 2 in poi:
- `colab_carica.sh` ricarica solo le lezioni senza trascrizione, usando l'audio già compresso;
- la cella del passo 5 va rieseguita nel nuovo notebook.

## Problemi già incontrati

| Sintomo | Causa e rimedio |
|---|---|
| Il runtime sparisce da `list_runtimes` dopo 90-100 minuti | Colab lo ha chiuso per inattività: serve la cella del passo 5. |
| Il runtime si chiude quando l'utente abbassa lo schermo del portatile | Il PC va in sospensione e upload e download si fermano. Blocca la sospensione come al passo 4 della skill. |
| Upload lentissimo, minuti per file | Audio non compresso, oppure upload in parallelo con l'installazione di `colab_avvia.py`. Usa `colab_carica.sh`, che comprime. |
| `execute_code` va in timeout | Le chiamate con attese lunghe (oltre 60-90 s circa) scadono lato client, ma il codice continua a girare. Tieni le chiamate brevi e segui l'avanzamento con `colab_pull.sh`. |
| `open() got an unexpected keyword argument 'metadata_errors'` | Le versioni recenti di PyAV non sono compatibili con faster-whisper 1.2.1. `trascrivi_batch.py` decodifica già l'audio con ffmpeg. |
| `libcublas.so.12 is not found` | Mancano le librerie CUDA 12: `colab_avvia.py` le installa e imposta `LD_LIBRARY_PATH`. Un test con un tono sintetico non lo rivela, perché il filtro VAD non trova parlato e il modello non parte: prova sempre su parlato vero. |
| curl risponde 401/403, oppure `ERRORE UPLOAD … riprovo` in loop | Il token è scaduto. Rifai `list_runtimes`, esporta il token nuovo e rilancia gli script. |
| `CUDA out of memory` | Lancia `colab_avvia.py` con `--batch` più basso: 8 va bene su una T4 da 15 GB con due worker. |
