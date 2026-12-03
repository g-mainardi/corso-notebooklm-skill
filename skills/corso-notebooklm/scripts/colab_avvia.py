"""Runs ON the Colab runtime: installs faster-whisper and the CUDA 12 libraries it needs, then starts a background
queue of N workers over /content/audio/*.m4a and returns at once.

usage (from execute_code): subprocess.run(["python", "/content/colab_avvia.py", "--lang", "it", "--out", DIR], ...)
Expects /content/trascrivi_batch.py. The audio may still be arriving: colab_carica.sh uploads each file to
/content/arrivo and renames it into /content/audio only once complete, so a worker never reads a partial file, and
creates /content/audio_finito at the end. Each worker takes the largest file not yet claimed, so the transcription
starts with the first upload and the workers finish close together. Workers write <name>.txt into --out, normally
a folder of the user's Google Drive (mounted by the notebook cell) so the transcripts outlive the runtime, and log to
/content/log_w<i>.txt, with a single FINE line when the queue is empty and the upload is over: follow them with
colab_pull.sh. Two workers share a T4 well (about 14-16x real time each); batch 8 fits its 15 GB.
"""
import argparse
import glob
import importlib
import os
import subprocess
import sys
import threading
import time

p = argparse.ArgumentParser()
p.add_argument("--lang", required=True)
p.add_argument("--workers", type=int, default=2)
p.add_argument("--batch", type=int, default=8)
p.add_argument("--out", default="/content/transcripts", help="transcripts folder, e.g. /content/drive/MyDrive/X")
p.add_argument("--coda", action="store_true", help=argparse.SUPPRESS)  # internal: run the queue in this process
a = p.parse_args()

# without the mount the transcripts would land on the runtime's disk and vanish with it
if a.out.startswith("/content/drive/") and not os.path.isdir("/content/drive/MyDrive"):
    sys.exit("Drive non montato: esegui prima nel notebook la cella che monta Drive")
for d in ("/content/audio", "/content/arrivo", a.out):
    os.makedirs(d, exist_ok=True)

if not a.coda:
    # a second launch (e.g. retried after an execute_code timeout) would transcribe every file twice
    PID = "/content/coda.pid"
    try:
        os.kill(int(open(PID).read()), 0)
        sys.exit("coda già avviata: segui i log con colab_pull.sh")
    except (OSError, ValueError):
        open(PID, "w").write(str(os.getpid()))
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "faster-whisper", "nvidia-cublas-cu12",
                    "nvidia-cudnn-cu12==9.*"], check=True)
    for i in range(a.workers):
        open(f"/content/log_w{i}.txt", "w").close()
    # the queue's own errors go to log_w0.txt, where colab_pull.sh shows them
    proc = subprocess.Popen([sys.executable, __file__, "--coda", "--lang", a.lang, "--workers", str(a.workers),
                             "--batch", str(a.batch), "--out", a.out], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=open("/content/log_w0.txt", "a"), start_new_session=True)
    open(PID, "w").write(str(proc.pid))
    n = len(glob.glob("/content/audio/*.m4a"))
    print(f"coda avviata (pid {proc.pid}): {a.workers} worker, {n} file già arrivati, log /content/log_w<i>.txt")
    sys.exit()

# Colab ships CUDA 13; ctranslate2 needs the CUDA 12 cuBLAS/cuDNN from pip (namespace packages: use __path__)
libs = [os.path.join(list(importlib.import_module(m).__path__)[0], "lib") for m in ("nvidia.cublas", "nvidia.cudnn")]
env = dict(os.environ, LD_LIBRARY_PATH=":".join(libs + [os.environ.get("LD_LIBRARY_PATH", "")]))
lock, claimed = threading.Lock(), set()


def next_file():
    with lock:
        todo = [f for f in glob.glob("/content/audio/*.m4a") if f not in claimed
                and not os.path.exists(f"{a.out}/{os.path.basename(f)[:-4]}.txt")]
        if todo:
            f = max(todo, key=os.path.getsize)
            claimed.add(f)
            return f
    return None


def worker(i):
    log = open(f"/content/log_w{i}.txt", "a", buffering=1)
    while True:
        f = next_file()
        if f is None:
            if os.path.exists("/content/audio_finito"):
                break
            time.sleep(20)
            continue
        proc = subprocess.Popen([sys.executable, "/content/trascrivi_batch.py", f, "--outdir", a.out,
                                 "--lang", a.lang, "--batch", str(a.batch)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        for line in proc.stdout:
            if not line.startswith("FINE"):  # one FINE per file would make colab_pull.sh stop early
                log.write(line)
        proc.wait()
    log.write(f"FINE {time.strftime('%T')}: coda vuota\n")


threads = [threading.Thread(target=worker, args=(i,)) for i in range(a.workers)]
for t in threads:
    t.start()
for t in threads:
    t.join()
