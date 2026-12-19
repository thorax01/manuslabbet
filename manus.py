"""Gemensamt: inställningar, sökvägar och anrop till Ollama (bara standardbiblioteket)."""
import json
import os
import time
import urllib.error
import urllib.request

ROT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROT, "data")
MANUS_JSON = os.path.join(DATA, "manus.json")
DELAR_JSON = os.path.join(DATA, "delar.json")
INDEX_NPY = os.path.join(DATA, "index.npy")
KARTA_JSON = os.path.join(DATA, "karta.json")
KARTA_CACHE = os.path.join(DATA, "karta_cache")

# Så länge ligger modellerna kvar på grafikkortet efter senaste frågan (Ollamas standard är 5 minuter).
HALL_KVAR = "30m"


def las_config():
    sokvag = os.path.join(ROT, "config.json")
    if not os.path.exists(sokvag):
        raise SystemExit("Hittar inte config.json – kopiera config.exempel.json och fyll i dina filer.")
    with open(sokvag, encoding="utf-8") as f:
        return json.load(f)


def las_json(sokvag):
    with open(sokvag, encoding="utf-8") as f:
        return json.load(f)


def skriv_json(sokvag, data):
    os.makedirs(os.path.dirname(sokvag), exist_ok=True)
    tmp = sokvag + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, sokvag)


def _post(cfg, sokvag, kropp, timeout=600):
    req = urllib.request.Request(
        cfg["ollama"].rstrip("/") + sokvag,
        data=json.dumps(kropp).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    # Ibland kraschar Ollama när modellen laddas (CUDA-fel). Det går över, så försök igen.
    for paus in (3, 6, None):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code != 500 or paus is None:
                raise
            time.sleep(paus)


def embed(cfg, texter):
    """Returnerar en lista med vektorer, en per text."""
    with _post(cfg, "/api/embed", {"model": cfg["embeddingmodell"], "input": texter,
                                   "keep_alive": HALL_KVAR}) as svar:
        return json.load(svar)["embeddings"]


def chatt(cfg, meddelanden, schema=None, temperatur=0.2, kontext=16384):
    """Ett helt svar på en gång. Med schema tvingas svaret till JSON och tolkas."""
    kropp = {
        "model": cfg["chattmodell"],
        "messages": meddelanden,
        "stream": False,
        "think": False,
        "options": {"temperature": temperatur, "num_ctx": kontext},
    }
    if schema:
        kropp["format"] = schema
    with _post(cfg, "/api/chat", kropp, timeout=1800) as svar:
        text = json.load(svar)["message"]["content"]
    return json.loads(text) if schema else text


def forladda(cfg, meddelanden):
    """Laddar båda modellerna och kör ett kort anrop, så att första riktiga frågan går fort."""
    embed(cfg, ["start"])
    for _ in chatt_strom(cfg, meddelanden, max_ord=1):
        pass


def ar_laddad(cfg):
    """Ligger chattmodellen redan i minnet?"""
    with urllib.request.urlopen(cfg["ollama"].rstrip("/") + "/api/ps", timeout=5) as svar:
        namn = {m["name"] for m in json.load(svar).get("models", [])}
    modell = cfg["chattmodell"]
    return modell in namn or modell + ":latest" in namn


def slapp(cfg):
    """Frigör grafikminnet direkt i stället för efter HALL_KVAR."""
    for modell in (cfg["chattmodell"], cfg["embeddingmodell"]):
        _post(cfg, "/api/generate", {"model": modell, "keep_alive": 0}, timeout=5).close()


def chatt_strom(cfg, meddelanden, temperatur=0.3, kontext=24576, max_ord=None, vid_tanke=None):
    """Ger svaret bit för bit (för webbsidan).

    Med vid_tanke får modellen tänka igenom svaret först; funktionen anropas en gång när den börjar.
    """
    kropp = {
        "model": cfg["chattmodell"],
        "messages": meddelanden,
        "stream": True,
        "think": bool(vid_tanke),
        "keep_alive": HALL_KVAR,
        "options": {"temperature": temperatur, "num_ctx": kontext},
    }
    if max_ord:
        kropp["options"]["num_predict"] = max_ord
    with _post(cfg, "/api/chat", kropp, timeout=1800) as svar:
        for rad in svar:
            if not rad.strip():
                continue
            bit = json.loads(rad)
            if "error" in bit:
                raise RuntimeError(bit["error"])
            if vid_tanke and bit.get("message", {}).get("thinking"):
                vid_tanke()
                vid_tanke = None
            text = bit.get("message", {}).get("content", "")
            if text:
                yield text
            if bit.get("done"):
                break
