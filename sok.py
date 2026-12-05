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
- Citera gärna korta bitar ordagrant när det hjälper."""


class Sok:
    def __init__(self):
        self.cfg = manus.las_config()
        self.delar = manus.las_json(manus.DELAR_JSON)
        self.v = np.load(manus.INDEX_NPY)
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

    def meddelanden(self, fraga, traffar):
        # Utdragen i berättelsens ordning, så att modellen ser förloppet.
        ordnade = sorted(traffar, key=lambda d: (d["bok"], d["nr"], d["stycke"]))
        utdrag = "\n\n".join(
            f"[{d['bok']}, kap {d['nr']} – {d['titel']}]\n{d['text']}" for d in ordnade
        )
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
    for bit in manus.chatt_strom(s.cfg, s.meddelanden(fraga, traffar)):
        print(bit, end="", flush=True)
    print()


if __name__ == "__main__":
    main()
