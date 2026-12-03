#!/usr/bin/env bash
# Follow the Colab workers started by colab_avvia.py: print new OK/ERRORE/FINE lines from their logs and download
# each finished transcript into DEST. Exits when every worker has printed FINE.
# usage: COLAB_URL=... COLAB_TOKEN=... colab_pull.sh DEST [N_WORKERS] [REMOTE_DIR]   (in the background, e.g. Monitor)
# REMOTE_DIR is the --out of colab_avvia.py without the leading slash (default content/transcripts), for example
# content/drive/MyDrive/corso-notebooklm/X.
# URL and token come from the Colab MCP's list_runtimes (connectionInfo); the token expires after about an hour:
# when downloads start failing, list the runtimes again and restart this script with the new token.
set -u
DEST=$1 N=${2:-2}
R=$(python3 -I -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "${3:-content/transcripts}")
U="$COLAB_URL"; H="X-Colab-Runtime-Proxy-Token: $COLAB_TOKEN"
mkdir -p "$DEST"
seen=""
while true; do
  logs=$(for ((i = 0; i < N; i++)); do curl -sf -H "$H" "$U/files/content/log_w$i.txt" | sed "s/^/[w$i] /"; done)
  echo "$logs" | grep -E '^\[w[0-9]+\] (OK|ERRORE|FINE)|Traceback|Error' | while read -r l; do grep -qxF "$l" <<<"$seen" || echo "$l"; done
  seen="$logs"
  if ! listing=$(curl -sf -H "$H" "$U/api/contents/$R"); then
    # expired token or runtime gone: say it once, not on every poll
    [ -n "${down:-}" ] || echo "ERRORE: il runtime non risponde (token scaduto o runtime chiuso): rinnova il token con list_runtimes"
    down=1; sleep 30; continue
  fi
  down=""
  for n in $(echo "$listing" | python3 -I -c "import sys,json,urllib.parse;[print(urllib.parse.quote(c['name'])) for c in json.load(sys.stdin)['content'] if c['name'].endswith('.txt')]"); do
    f="$DEST/$(python3 -I -c "import sys,urllib.parse;print(urllib.parse.unquote(sys.argv[1]))" "$n")"
    [ -s "$f" ] || { curl -sf -H "$H" "$U/files/$R/$n" -o "$f.part" && mv "$f.part" "$f" && echo "SCARICATO $(basename "$f")"; }
  done
  [ "$(echo "$logs" | grep -c '\] FINE')" -ge "$N" ] && { echo "TUTTO FINITO: $(ls "$DEST"/*.txt | wc -l) trascrizioni in $DEST"; exit 0; }
  sleep 30
done
