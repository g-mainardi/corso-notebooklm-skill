#!/usr/bin/env bash
# Extract the audio of every recording in VIDEO_DIR into AUDIO_DIR/<name>.m4a, ready for Whisper.
# usage: estrai_audio.sh VIDEO_DIR AUDIO_DIR
# AAC audio at a normal level is copied as is (lossless and fast). A quiet recording (integrated loudness under
# -26 LUFS, e.g. a lecture captured by a distant microphone) or a non-AAC track is re-encoded to AAC 192k,
# normalized to -20 LUFS with a 60 Hz high-pass, so the voice is clear. Files already extracted are skipped.
# -copyinkf: some MKV muxers (e.g. OBS) mark no AAC packet as a keyframe and a plain copy then drops them all.
# Every output is checked against the source duration, so a truncated extraction is reported, not kept.
set -u
IN=$1 OUT=$2
mkdir -p "$OUT"
shopt -s nullglob nocaseglob
for f in "$IN"/*.{mp4,m4v,mkv,mov,webm,avi,m4a,mp3,wav}; do
  b=$(basename "${f%.*}"); o="$OUT/$b.m4a"; tmp="$OUT/.$b.tmp.m4a"
  [ -s "$o" ] && continue
  codec=$(ffprobe -v error -select_streams a:0 -show_entries stream=codec_name -of csv=p=0 "$f")
  lufs=$(ffmpeg -nostdin -hide_banner -i "$f" -map 0:a:0 -af ebur128=framelog=quiet -f null - 2>&1 | awk '$1 == "I:" {v = $2} END {print v}')
  if [ "$codec" = aac ] && awk -v l="$lufs" 'BEGIN {exit !(l >= -26)}'; then
    ffmpeg -nostdin -v error -y -i "$f" -vn -map 0:a:0 -c:a copy -copyinkf -movflags +faststart "$tmp" && how="copiato"
  else
    ffmpeg -nostdin -v error -y -i "$f" -vn -map 0:a:0 -af "highpass=f=60,loudnorm=I=-20:TP=-1.5:LRA=11" \
      -ar 48000 -c:a aac -b:a 192k -movflags +faststart "$tmp" && how="normalizzato"
  fi
  dur() { ffprobe -v error -show_entries format=duration -of csv=p=0 "$1" 2>/dev/null; }
  if [ -s "$tmp" ] && ! awk -v a="$(dur "$tmp")" -v v="$(dur "$f")" 'BEGIN {exit !(a + 0 >= (v + 0) - 60)}'; then
    echo "ERRORE $b: audio di $(dur "$tmp") s su $(dur "$f") s"; rm -f "$tmp"; continue
  fi
  if [ -s "$tmp" ]; then mv "$tmp" "$o"; echo "OK $b ($codec, $lufs LUFS, $how)"; else rm -f "$tmp"; echo "ERRORE $b"; fi
done
echo "FINE: $(ls "$OUT"/*.m4a 2>/dev/null | wc -l) file in $OUT"
