"""Steg 4: webbsidan. Startar en server som bara går att nå från den egna datorn:
http://localhost:8765
"""
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import manus
from sok import Sok

PORT = 8765
WEB = os.path.join(manus.ROT, "web")
sok = None
las = threading.Lock()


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
            with las:  # en fråga i taget till grafikkortet
                traffar = sok.sok(fraga, antal=int(indata.get("antal", 10)), bok=indata.get("bok") or None)
                rad({"kallor": [{k: d[k] for k in ("id", "kapitel", "bok", "nr", "titel", "stycke", "text", "poang")}
                                for d in traffar]})
                for bit in manus.chatt_strom(sok.cfg, sok.meddelanden(fraga, traffar)):
                    rad({"text": bit})
            rad({"klar": True})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            rad({"fel": str(e)})


def main():
    global sok
    if not os.path.exists(manus.INDEX_NPY):
        raise SystemExit("Indexet saknas – kör först python las_in.py och python indexera.py")
    sok = Sok()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Hanterare)
    url = f"http://localhost:{PORT}"
    print(f"Manuslabbet körs på {url}  (Ctrl+C avslutar)")
    if "--ingen-webblasare" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
