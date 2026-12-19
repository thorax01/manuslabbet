"""Sökning i manuset och frågor till den lokala språkmodellen."""
import re
import sys

import numpy as np

import manus

SYSTEM = """Du är en noggrann läsassistent åt författaren till en roman på svenska.
Du får utdrag ur manuset (märkta med bok och kapitel) och en fråga från författaren.
- Svara på svenska, sakligt och konkret.
- Bygg svaret enbart på utdragen. Gissa inte och hitta inte på händelser.
- Hänvisa till var det står, t.ex. (Bok ett, kap 3).
- Räcker utdragen inte för att svara säkert, säg det och säg vad som saknas.
- Citera gärna korta bitar ordagrant när det hjälper.
- Utdragen innehåller ofta "han" och "hon" utan namn. Ta reda på vem som menas genom att läsa meningarna före, och byt aldrig person bara för att ett namn nämns strax efteråt. Är det oklart vem som menas, säg det.
- Tillskriv bara en person sådant som texten säger om just den personen."""

# Så många stycken före och efter varje träff får modellen också läsa. Utan dem kan ett utdrag
# börja med "Hon ..." utan att det går att veta vem som menas.
STYCKEN_FORE = 4
STYCKEN_EFTER = 1


class Sok:
    def __init__(self):
        self.cfg = manus.las_config()
        self.delar = manus.las_json(manus.DELAR_JSON)
        self.v = np.load(manus.INDEX_NPY)
        self.kapitel = {k["id"]: k for k in manus.las_json(manus.MANUS_JSON)}
        self.texter_lagre = [d["text"].lower() for d in self.delar]

    def sok(self, fraga, antal=10, bok=None):
        q = np.array(manus.embed(self.cfg, [fraga])[0], dtype=np.float32)
        q /= np.linalg.norm(q)
        poang = self.v @ q
        # Lite extra för bitar som innehåller frågans ord ordagrant (särskilt namn).
        ord_ = [o for o in re.findall(r"\w+", fraga.lower()) if len(o) > 3]
        if ord_:
            traff = np.array([sum(o in t for o in ord_) / len(ord_) for t in self.texter_lagre])
            poang = poang + 0.08 * traff
        if bok:
            poang = np.where([d["bok"] == bok for d in self.delar], poang, -9)
        basta = np.argsort(-poang)[:antal]
        return [dict(self.delar[i], poang=float(poang[i])) for i in basta]

    def sammanhang(self, traffar):
        """Träffarna med styckena runt omkring, i berättelsens ordning. Bitar som möts blir löpande text."""
        per_kapitel = {}
        for d in traffar:
            antal = len(self.kapitel[d["kapitel"]]["stycken"])
            slut = d["stycke"] + len(d["text"].split("\n"))
            per_kapitel.setdefault(d["kapitel"], set()).update(
                range(max(0, d["stycke"] - STYCKEN_FORE), min(antal, slut + STYCKEN_EFTER)))
        ut = []
        for kap in sorted((self.kapitel[k] for k in per_kapitel), key=lambda k: (k["bok"], k["nr"])):
            rader, forra = [], None
            for i in sorted(per_kapitel[kap["id"]]):
                if forra is not None and i != forra + 1:
                    rader.append("[...]")
                rader.append(kap["stycken"][i])
                forra = i
            ut.append(f"[{kap['bok']}, kap {kap['nr']} – {kap['titel']}]\n" + "\n".join(rader))
        return "\n\n".join(ut)

    def meddelanden(self, fraga, traffar):
        utdrag = self.sammanhang(traffar)
        return [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"UTDRAG UR MANUSET:\n\n{utdrag}\n\nFRÅGA: {fraga}"},
        ]


def main():
    if len(sys.argv) < 2:
        raise SystemExit('Användning: python sok.py "din fråga"')
    fraga = " ".join(sys.argv[1:])
    s = Sok()
    traffar = s.sok(fraga)
    print("Källor:", ", ".join(f"{d['bok']} kap {d['nr']}" for d in traffar))
    print()
    for bit in manus.chatt_strom(s.cfg, s.meddelanden(fraga, traffar),
                                 vid_tanke=lambda: print("(tänker ...)\n", flush=True)):
        print(bit, end="", flush=True)
    print()


if __name__ == "__main__":
    main()
