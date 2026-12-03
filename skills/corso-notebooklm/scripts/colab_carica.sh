#!/usr/bin/env bash
# Compress and upload to Colab every lecture of AUDIO_DIR not yet transcribed in TRANSCRIPTS_DIR, two at a time.
# usage: COLAB_URL=... COLAB_TOKEN=... colab_carica.sh AUDIO_DIR TRANSCRIPTS_DIR CACHE_DIR
# Each file is first compressed to Opus 32k, 16 kHz mono (what Whisper uses anyway) in CACHE_DIR: about 15 MB per
# hour of lecture instead of ~90, so the upload takes seconds per file. The compressed copy keeps the .m4a name.
# Each upload goes to content/arrivo and is renamed into content/audio only when complete, so the queue started by
# colab_avvia.py never reads a partial file; at the end content/audio_finito tells the workers to stop when idle.
# Files already in content/audio are skipped, so after a new runtime or token just run it again.
# CACHE_DIR can be deleted when the transcription is over.
set -u
AUDIO=$1 TR=$2 CACHE=$3
UP="$(dirname "$(realpath "$0")")/colab_upload.py"
H="X-Colab-Runtime-Proxy-Token: $COLAB_TOKEN"
api() { curl -sf -H "$H" -H "Content-Type: application/json" "$@"; }
mkdir -p "$CACHE"
for d in arrivo audio; do api -X PUT -d '{"type":"directory"}' "$COLAB_URL/api/contents/content/$d" >/dev/null; done

lane() {
  local k=$1 i=0 f n c
  for f in "$AUDIO"/*.m4a; do
    i=$((i + 1)); [ $((i % 2)) -eq "$k" ] || continue
    n=$(basename "$f"); c="$CACHE/$n"
    [ -s "$TR/${n%.m4a}.txt" ] && continue
    api "$COLAB_URL/api/contents/content/audio/$n?content=0" >/dev/null && continue
    if [ ! -s "$c" ]; then
      ffmpeg -nostdin -v error -y -i "$f" -ac 1 -ar 16000 -c:a libopus -b:a 32k -application voip -f mp4 "$c.tmp" &&
        mv "$c.tmp" "$c" || { rm -f "$c.tmp"; echo "ERRORE COMPRESSIONE $n"; continue; }
    fi
    until python3 -I "$UP" content/arrivo "$c" >/dev/null 2>&1 &&
          api -X PATCH -d "{\"path\": \"content/audio/$n\"}" "$COLAB_URL/api/contents/content/arrivo/$n" >/dev/null; do
      echo "ERRORE UPLOAD $n (token scaduto o runtime chiuso?), riprovo tra 60 s"; sleep 60
    done
    echo "CARICATO $(date +%T) $n"
  done
}
lane 0 & lane 1 & wait
echo '{"type":"file","format":"text","content":""}' | api -X PUT -d @- "$COLAB_URL/api/contents/content/audio_finito" >/dev/null
echo "UPLOAD FINITO: $(api "$COLAB_URL/api/contents/content/audio" | python3 -I -c "import sys,json;print(len(json.load(sys.stdin)['content']))") file su Colab"
