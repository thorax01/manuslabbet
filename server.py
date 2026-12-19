"""Steg 4: webbsidan. Startar en server som bara går att nå från den egna datorn:
http://localhost:8765
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import manus
from sok import SYSTEM, Sok

PORT = 8765
WEB = os.path.join(manus.ROT, "web")
sok = None
las = threading.Lock()
forladdar = threading.Event()  # satt medan modellerna laddas vid start


class Hanterare(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def skicka(self, kod, data, typ="application/json; charset=utf-8"):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False)
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        sokvag = self.path.split("?")[0]
        if sokvag == "/":
            with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
                return self.skicka(200, f.read(), "text/html; charset=utf-8")
        if sokvag == "/api/karta":
            if not os.path.exists(manus.KARTA_JSON):
                return self.skicka(404, {"fel": "Kartan finns inte än – kör python kartlagg.py"})
            return self.skicka(200, manus.las_json(manus.KARTA_JSON))
        if sokvag == "/api/info":
            kapitel = manus.las_json(manus.MANUS_JSON)
            return self.skicka(200, {
                "bocker": sorted({k["bok"] for k in kapitel}, key=[k["bok"] for k in kapitel].index),
                "modell": sok.cfg["chattmodell"],
                "bitar": len(sok.delar),
                "kapitel": [{"id": k["id"], "bok": k["bok"], "nr": k["nr"], "titel": k["titel"],
                             "ord": sum(len(s.split()) for s in k["stycken"])} for k in kapitel],
            })
        if sokvag.startswith("/api/kapitel/"):
            from urllib.parse import unquote
            kid = unquote(sokvag[len("/api/kapitel/"):])
            for k in manus.las_json(manus.MANUS_JSON):
                if k["id"] == kid:
                    return self.skicka(200, k)
            return self.skicka(404, {"fel": "okänt kapitel"})
        self.skicka(404, {"fel": "finns inte"})

    def do_POST(self):
        if self.path == "/api/avsluta":
            self.skicka(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if self.path != "/api/fraga":
            return self.skicka(404, {"fel": "finns inte"})
        langd = int(self.headers.get("Content-Length", 0))
        indata = json.loads(self.rfile.read(langd) or b"{}")
        fraga = (indata.get("fraga") or "").strip()
        if not fraga:
            return self.skicka(400, {"fel": "tom fråga"})
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        def rad(obj):
            self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()

        try:
            if forladdar.is_set() or not manus.ar_laddad(sok.cfg):
                rad({"steg": "startar"})
            # Noggrant: modellen tänker igenom svaret först. Snabbt: den svarar direkt.
            vid_tanke = (lambda: rad({"steg": "tanker"})) if indata.get("noggrant", True) else None
            with las:  # en fråga i taget till grafikkortet
                traffar = sok.sok(fraga, antal=int(indata.get("antal", 10)), bok=indata.get("bok") or None)
                rad({"kallor": [{k: d[k] for k in ("id", "kapitel", "bok", "nr", "titel", "stycke", "text", "poang")}
                                for d in traffar]})
                for bit in manus.chatt_strom(sok.cfg, sok.meddelanden(fraga, traffar),
                                             vid_tanke=vid_tanke):
                    rad({"text": bit})
            rad({"klar": True})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            rad({"fel": str(e)})


def redan_igang():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def se_till_att_ollama_kor(cfg):
    """Startar Ollama i bakgrunden om det inte redan körs."""
    def svarar():
        try:
            urllib.request.urlopen(cfg["ollama"].rstrip("/") + "/api/version", timeout=2).close()
            return True
        except OSError:
            return False
    if svarar():
        return
    exe = shutil.which("ollama") or os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
    if not os.path.exists(exe):
        print("Hittar inte Ollama – starta det själv.")
        return
    subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(30):
        if svarar():
            return
        time.sleep(0.5)


def forladda():
    """Laddar modellerna i bakgrunden medan man skriver sin första fråga."""
    try:
        manus.forladda(sok.cfg, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "Hej"}])
        print("Språkmodellen är laddad.")
    except Exception as e:
        print(f"Kunde inte ladda språkmodellen i förväg: {e}")
    finally:
        forladdar.clear()


def main():
    global sok
    # Startad utan fönster (pythonw, t.ex. från skrivbordsikonen): skriv utskrifter till en loggfil.
    if sys.stdout is None:
        os.makedirs(manus.DATA, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(manus.DATA, "server.log"), "w", encoding="utf-8", buffering=1)
    url = f"http://localhost:{PORT}"
    if redan_igang():
        webbrowser.open(url)
        return
    if not os.path.exists(manus.INDEX_NPY):
        raise SystemExit("Indexet saknas – kör först python las_in.py och python indexera.py")
    sok = Sok()
    se_till_att_ollama_kor(sok.cfg)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Hanterare)
    forladdar.set()
    threading.Thread(target=forladda, daemon=True).start()
    print(f"Manuslabbet körs på {url}  (Ctrl+C eller knappen Avsluta på sidan stänger)")
    if "--ingen-webblasare" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    try:
        manus.slapp(sok.cfg)
    except OSError as e:
        print(f"Kunde inte frigöra grafikminnet: {e}")


if __name__ == "__main__":
    main()
