"""Steg 2: delar upp manuset i bitar på ca 200 ord och räknar fram en vektor (embedding)
per bit med grafikkortet. Resultat: data/delar.json och data/index.npy.
"""
import time

import numpy as np

import manus

MAL_ORD = 200      # ungefärlig storlek på en bit
OVERLAPP = 1       # så många stycken delas med föregående bit


def dela(kapitel):
    delar = []
    for kap in kapitel:
        st = kap["stycken"]
        i = 0
        while i < len(st):
            j, ord_ = i, 0
            while j < len(st) and (ord_ < MAL_ORD or j == i):
                ord_ += len(st[j].split())
                j += 1
            delar.append({
                "id": len(delar),
                "kapitel": kap["id"],
                "bok": kap["bok"],
                "nr": kap["nr"],
                "titel": kap["titel"],
                "stycke": i,
                "text": "\n".join(st[i:j]),
            })
            if j >= len(st):
                break
            i = max(i + 1, j - OVERLAPP)
    return delar


def main():
    cfg = manus.las_config()
    kapitel = manus.las_json(manus.MANUS_JSON)
    delar = dela(kapitel)
    print(f"{len(delar)} bitar, räknar vektorer med {cfg['embeddingmodell']} ...")
    start = time.time()
    vektorer = []
    for i in range(0, len(delar), 32):
        grupp = delar[i:i + 32]
        # Kapitelrubriken följer med så att sökningen vet var biten hör hemma.
        texter = [f"{d['bok']}, kapitel {d['nr']} ({d['titel']})\n{d['text']}" for d in grupp]
        vektorer.extend(manus.embed(cfg, texter))
        print(f"\r  {min(i + 32, len(delar))}/{len(delar)}", end="", flush=True)
    v = np.array(vektorer, dtype=np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    np.save(manus.INDEX_NPY, v)
    manus.skriv_json(manus.DELAR_JSON, delar)
    print(f"\nKlart på {time.time() - start:.0f} s. Vektorer: {v.shape}")


if __name__ == "__main__":
    main()
