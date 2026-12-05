"""Steg 1: läser Word-filerna i config.json och sparar texten kapitel för kapitel i data/manus.json.

Ett nytt kapitel börjar vid varje stycke med formatet Rubrik 1 (Heading 1).
Rubrik 2 som börjar med "Slut" (t.ex. "Slut på kapitel ett") hoppas över.
"""
import os
import re

import docx

import manus


def ar_rubrik(stycke, niva):
    namn = (stycke.style.name or "").lower()
    return namn in (f"heading {niva}", f"rubrik {niva}")


def las_fil(sokvag):
    """Ger en lista med kapitel: {titel, stycken}."""
    dok = docx.Document(sokvag)
    kapitel = []
    aktuellt = None
    for st in dok.paragraphs:
        text = st.text.strip()
        if not text:
            continue
        if ar_rubrik(st, 1):
            aktuellt = {"titel": text.rstrip(":"), "stycken": []}
            kapitel.append(aktuellt)
            continue
        if ar_rubrik(st, 2) and text.lower().startswith("slut"):
            continue
        if aktuellt is None:
            # Text före första rubriken: döp efter filen.
            aktuellt = {"titel": os.path.splitext(os.path.basename(sokvag))[0], "stycken": []}
            kapitel.append(aktuellt)
        aktuellt["stycken"].append(text)
    return [k for k in kapitel if k["stycken"]]


def main():
    cfg = manus.las_config()
    alla = []
    for bok in cfg["bocker"]:
        nr = 0
        for fil in bok["filer"]:
            if not os.path.exists(fil):
                print(f"  ! saknas: {fil}")
                continue
            for kap in las_fil(fil):
                nr += 1
                # "3. Kondensstrimmor" -> titel utan siffra
                titel = re.sub(r"^\d+\.\s*", "", kap["titel"])
                alla.append({
                    "id": f"{bok['namn']}|{nr}",
                    "bok": bok["namn"],
                    "nr": nr,
                    "titel": titel,
                    "stycken": kap["stycken"],
                })
    manus.skriv_json(manus.MANUS_JSON, alla)
    for bok in cfg["bocker"]:
        kap = [k for k in alla if k["bok"] == bok["namn"]]
        ord_ = sum(len(s.split()) for k in kap for s in k["stycken"])
        print(f"{bok['namn']}: {len(kap)} kapitel, {ord_} ord")
    print(f"Sparat i {manus.MANUS_JSON}")


if __name__ == "__main__":
    main()
