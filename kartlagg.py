"""Steg 3: berättelsekartan. Språkmodellen läser manuset bit för bit (ca 2 500 ord) och
plockar ut personer, relationer och händelser. Sedan slås namnen ihop, förekomster per
kapitel räknas och varje huvudperson får en kort sammanfattning. Resultat: data/karta.json.

Svaren per bit sparas i data/karta_cache/, så en avbruten körning fortsätter där den
slutade, och efter en ändring i manuset läses bara de bitar om som har ändrats.
"""
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict

import manus

BIT_ORD = 2500

UTDRAG_SCHEMA = {
    "type": "object",
    "properties": {
        "personer": {"type": "array", "items": {"type": "object", "properties": {
            "namn": {"type": "string"},
            "andra_namn": {"type": "array", "items": {"type": "string"}},
            "beskrivning": {"type": "string"},
        }, "required": ["namn", "andra_namn", "beskrivning"]}},
        "relationer": {"type": "array", "items": {"type": "object", "properties": {
            "a": {"type": "string"}, "b": {"type": "string"}, "typ": {"type": "string"},
        }, "required": ["a", "b", "typ"]}},
        "handelser": {"type": "array", "items": {"type": "object", "properties": {
            "beskrivning": {"type": "string"},
            "personer": {"type": "array", "items": {"type": "string"}},
        }, "required": ["beskrivning", "personer"]}},
    },
    "required": ["personer", "relationer", "handelser"],
}

UTDRAG_PROMPT = """Du läser ett avsnitt ur en svensk roman ({plats}).
Plocka ut, bara utifrån texten:
- personer: alla namngivna personer (även djur, gudar och mytologiska väsen som agerar).
  "namn" = det fullständigaste namnet som används, "andra_namn" = smeknamn, förnamn,
  efternamn eller titlar som syftar på samma person i texten. "beskrivning" = en mening
  om vem personen är och vad hen gör i avsnittet.
- relationer: hur två personer hänger ihop (t.ex. "gifta", "mor och dotter", "terapeut och
  klient", "kollegor", "konflikt"). Använd namnen exakt som i listan över personer.
- handelser: de 2–6 viktigaste händelserna i avsnittet, en kort mening var, med de
  inblandade personernas namn.
Hitta inte på något som inte står i texten. Berättarens "jag" räknas bara om jaget har ett namn.

AVSNITT:
{text}"""


def bitar(kapitel):
    for kap in kapitel:
        st, i, del_nr = kap["stycken"], 0, 0
        while i < len(st):
            j, ord_ = i, 0
            while j < len(st) and ord_ < BIT_ORD:
                ord_ += len(st[j].split())
                j += 1
            # Lämna inte en liten rest på slutet.
            if len(" ".join(st[j:]).split()) < BIT_ORD // 3:
                j = len(st)
            del_nr += 1
            yield kap, del_nr, "\n".join(st[i:j])
            i = j


def las_bitar(cfg, kapitel):
    os.makedirs(manus.KARTA_CACHE, exist_ok=True)
    alla = list(bitar(kapitel))
    resultat = []
    start = time.time()
    for n, (kap, del_nr, text) in enumerate(alla, 1):
        nyckel = hashlib.sha1((cfg["chattmodell"] + text).encode("utf-8")).hexdigest()[:16]
        cache = os.path.join(manus.KARTA_CACHE, nyckel + ".json")
        if os.path.exists(cache):
            svar = manus.las_json(cache)
        else:
            plats = f"{kap['bok']}, kapitel {kap['nr']} \"{kap['titel']}\", del {del_nr}"
            prompt = UTDRAG_PROMPT.format(plats=plats, text=text)
            svar = manus.chatt(cfg, [{"role": "user", "content": prompt}],
                               schema=UTDRAG_SCHEMA, temperatur=0.1)
            manus.skriv_json(cache, svar)
        resultat.append((kap, svar))
        print(f"  {n}/{len(alla)}  {kap['bok']} kap {kap['nr']} del {del_nr}  "
              f"({len(svar['personer'])} personer)  {time.time() - start:.0f} s", flush=True)
    return resultat


# ---------- sammanslagning ----------

def nyckel_for(namn):
    return re.sub(r"\s+", " ", namn.strip().lower())


class Namn:
    """Union-find över namn som syftar på samma person."""
    def __init__(self):
        self.far = {}

    def hitta(self, x):
        self.far.setdefault(x, x)
        while self.far[x] != x:
            self.far[x] = self.far[self.far[x]]
            x = self.far[x]
        return x

    def foren(self, a, b):
        ra, rb = self.hitta(a), self.hitta(b)
        if ra != rb:
            self.far[rb] = ra


GRUPP_SCHEMA = {
    "type": "object",
    "properties": {"grupper": {"type": "array", "items": {
        "type": "array", "items": {"type": "string"}}}},
    "required": ["grupper"],
}


def slå_ihop_namn(cfg, resultat):
    namn = Namn()
    beskr = defaultdict(list)
    for _, svar in resultat:
        for p in svar["personer"]:
            k = nyckel_for(p["namn"])
            if not k:
                continue
            namn.hitta(k)
            for alt in p.get("andra_namn", []):
                ka = nyckel_for(alt)
                # Korta ord som "han", "mamma" eller titlar binder ihop fel personer.
                if len(ka) > 2 and ka not in ("mamma", "pappa", "doktorn", "terapeuten"):
                    namn.foren(k, ka)
            beskr[k].append(p["beskrivning"])

    # Låt modellen slå ihop det som återstår (t.ex. "Anna" och "Anna Berg").
    grupper = defaultdict(set)
    for k in list(namn.far):
        grupper[namn.hitta(k)].add(k)
    lista = sorted(" / ".join(sorted(g)) for g in grupper.values())
    prompt = ("Här är namn på personer ur en roman. Varje rad är redan en person (namn "
              "separerade med /). Ange vilka rader som säkert syftar på samma person, t.ex. "
              "när en rad bara har förnamnet och en annan hela namnet. Returnera bara "
              "grupper med två eller fler rader, med raderna exakt som de står. "
              "Slå inte ihop olika personer som bara delar efternamn.\n\n" + "\n".join(lista))
    try:
        svar = manus.chatt(cfg, [{"role": "user", "content": prompt}], schema=GRUPP_SCHEMA)
        for grupp in svar["grupper"]:
            delar = [d for rad in grupp for d in rad.split(" / ")]
            delar = [nyckel_for(d) for d in delar if nyckel_for(d) in namn.far]
            for d in delar[1:]:
                namn.foren(delar[0], d)
    except Exception as e:  # sammanslagningen är en bonus
        print("  (namnsammanslagning med modellen misslyckades:", e, ")")
    return namn, beskr


def visningsnamn(varianter, raknat):
    # Det längsta namnet bland dem som faktiskt förekommer ofta.
    ofta = [v for v in varianter if raknat.get(v, 0) > 0] or list(varianter)
    return max(ofta, key=lambda v: (len(v.split()), raknat.get(v, 0)))


def rakna_forekomster(kapitel, varianter):
    """Antal gånger något av namnen står i varje kapitel (hela ord, skiftlägesokänsligt)."""
    m = re.compile(r"\b(" + "|".join(re.escape(v) for v in sorted(varianter, key=len, reverse=True))
                   + r")(s)?\b", re.IGNORECASE)
    per_kap, per_var = {}, Counter()
    for kap in kapitel:
        text = "\n".join(kap["stycken"])
        hitt = m.findall(text)
        if hitt:
            per_kap[kap["id"]] = len(hitt)
            for h, _ in hitt:
                per_var[h.lower()] += 1
    return per_kap, per_var


def main():
    cfg = manus.las_config()
    kapitel = manus.las_json(manus.MANUS_JSON)
    resultat = las_bitar(cfg, kapitel)
    print("Slår ihop namn ...")
    namn, beskr = slå_ihop_namn(cfg, resultat)

    grupper = defaultdict(set)
    for k in list(namn.far):
        grupper[namn.hitta(k)].add(k)

    personer = {}
    for rot, varianter in grupper.items():
        per_kap, per_var = rakna_forekomster(kapitel, varianter)
        totalt = sum(per_kap.values())
        if totalt == 0:
            continue
        namn_visas = visningsnamn(varianter, per_var).title()
        personer[rot] = {
            "id": rot,
            "namn": namn_visas,
            "varianter": sorted(varianter),
            "kapitel": per_kap,
            "totalt": totalt,
            "beskrivningar": [b for v in varianter for b in beskr.get(v, [])],
        }

    # Relationer och händelser
    relationer = defaultdict(lambda: {"typer": Counter(), "kapitel": set()})
    handelser = []
    for kap, svar in resultat:
        for r in svar["relationer"]:
            a, b = namn.hitta(nyckel_for(r["a"])), namn.hitta(nyckel_for(r["b"]))
            if a == b or a not in personer or b not in personer:
                continue
            nyckel = tuple(sorted((a, b)))
            relationer[nyckel]["typer"][r["typ"].strip().lower()] += 1
            relationer[nyckel]["kapitel"].add(kap["id"])
        for h in svar["handelser"]:
            inbl = sorted({namn.hitta(nyckel_for(p)) for p in h["personer"]} & set(personer))
            handelser.append({"kapitel": kap["id"], "beskrivning": h["beskrivning"], "personer": inbl})

    # Sammanfattning per huvudperson (de 25 som förekommer mest)
    huvud = sorted(personer.values(), key=lambda p: -p["totalt"])[:25]
    print("Sammanfattar huvudpersonerna ...")
    for n, p in enumerate(huvud, 1):
        nyckel = hashlib.sha1(json.dumps(p["beskrivningar"], ensure_ascii=False).encode()).hexdigest()[:16]
        cache = os.path.join(manus.KARTA_CACHE, "sammanf_" + nyckel + ".txt")
        if os.path.exists(cache):
            with open(cache, encoding="utf-8") as f:
                p["sammanfattning"] = f.read()
        else:
            prompt = (f"Här är anteckningar om personen {p['namn']} från olika delar av en roman, "
                      "i berättelsens ordning. Skriv en sammanfattning på 2–4 meningar på svenska: "
                      "vem personen är och hur hen utvecklas. Bara det som står i anteckningarna.\n\n- "
                      + "\n- ".join(p["beskrivningar"][:60]))
            p["sammanfattning"] = manus.chatt(cfg, [{"role": "user", "content": prompt}]).strip()
            with open(cache, "w", encoding="utf-8") as f:
                f.write(p["sammanfattning"])
        print(f"  {n}/{len(huvud)} {p['namn']}", flush=True)

    karta = {
        "kapitel": [{"id": k["id"], "bok": k["bok"], "nr": k["nr"], "titel": k["titel"],
                     "ord": sum(len(s.split()) for s in k["stycken"])} for k in kapitel],
        "personer": [{k: v for k, v in p.items() if k != "beskrivningar"}
                     | {"beskrivningar": p["beskrivningar"][:12]}
                     for p in sorted(personer.values(), key=lambda p: -p["totalt"])],
        "relationer": [{"a": a, "b": b,
                        "typ": r["typer"].most_common(1)[0][0],
                        "alla_typer": [t for t, _ in r["typer"].most_common(4)],
                        "styrka": sum(r["typer"].values()),
                        "kapitel": sorted(r["kapitel"])}
                       for (a, b), r in relationer.items()],
        "handelser": handelser,
        "modell": cfg["chattmodell"],
        "skapad": time.strftime("%Y-%m-%d %H:%M"),
    }
    manus.skriv_json(manus.KARTA_JSON, karta)
    print(f"Klart: {len(karta['personer'])} personer, {len(karta['relationer'])} relationer, "
          f"{len(handelser)} händelser -> {manus.KARTA_JSON}")


if __name__ == "__main__":
    main()
