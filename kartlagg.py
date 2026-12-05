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
#
# Bara egennamn räknas: ett namn måste stå med stor bokstav mitt i en mening någonstans
# i manuset. Ett namn slås ihop med ett längre namn bara om alla dess ord finns i det
# (eller är förkortningar av dem), t.ex. "Al" -> "Albert Berg". Är det tvetydigt
# (två personer passar) blir namnet en egen person. Rollord som "gubben" och "mamma" binder alltså
# aldrig ihop olika personer.

ORD = re.compile(r"[^\W\d_][\w\-]*")


def ord_i(namn):
    return [t.lower() for t in ORD.findall(namn)]


def egennamn_i_texten(kapitel):
    """Ord med stor bokstav som står efter ett annat ord (alltså inte först i en mening)."""
    raknat = Counter()
    for kap in kapitel:
        for st in kap["stycken"]:
            for m in re.finditer(r"(?<=[\w,;] )([A-ZÅÄÖÉ][\w\-]*)", st):
                raknat[m.group(1)] += 1
    return raknat


PARTIKLAR = {"von", "af", "de", "van", "der", "la", "le", "di", "da"}


def giltigt(namn, egen):
    """Ett egennamn: alla ord med stor bokstav (utom adelspartiklar), minst två bokstäver,
    och något av orden står med stor bokstav mitt i en mening i manuset.
    "Annas pappa" eller "Per (i Bibeln)" är beskrivningar, inte namn."""
    if re.search(r"[()\[\]]", namn):
        return False
    toks = ORD.findall(namn)
    if not toks or any(not t[0].isupper() and t.lower() not in PARTIKLAR for t in toks):
        return False
    stora = [t for t in toks if t[0].isupper()]
    if all(len(t) < 2 for t in stora):
        return False
    return any(egen.get(t, 0) > 0 for t in stora)


def passar(toks, kanon_toks):
    return all(any(x == k or (len(x) >= 3 and k.startswith(x)) for k in kanon_toks) for x in toks)


class Personregister:
    def __init__(self, resultat, egen, olika=()):
        # Par av namn som aldrig får slås ihop (config.json: "olika_personer").
        self.olika = {frozenset((a.lower(), b.lower())) for a, b in olika}
        former = Counter()
        for _, svar in resultat:
            for p in svar["personer"]:
                for n in [p["namn"]] + list(p.get("andra_namn", [])):
                    n = re.sub(r"\s+", " ", n.strip())
                    if giltigt(n, egen):
                        former[n] += 1
        self.kanon = []          # [{id, toks, former}]
        self.form_till = {}      # form (gemener) -> kanon-index
        for n in sorted(former, key=lambda n: (-len(ord_i(n)), -former[n])):
            if n.lower() in self.form_till:
                continue
            t = ord_i(n)
            kand = [i for i, k in enumerate(self.kanon)
                    if passar(t, k["toks"]) and self.far_slas_ihop(n, k)]
            if len(kand) == 1:
                self.kanon[kand[0]]["former"].add(n)
                self.form_till[n.lower()] = kand[0]
            else:
                # Ny person – även när namnet är tvetydigt (passar flera), hellre en
                # person för mycket än två som slås ihop fel.
                self.kanon.append({"id": n.lower(), "toks": t, "former": {n}})
                self.form_till[n.lower()] = len(self.kanon) - 1

    def far_slas_ihop(self, namn, k):
        return not any(frozenset((namn.lower(), f.lower())) in self.olika for f in k["former"])

    def hitta(self, namn):
        """Kanoniskt id för ett namn ur modellens svar, eller None."""
        n = re.sub(r"\s+", " ", (namn or "").strip())
        if n.lower() in self.form_till:
            return self.kanon[self.form_till[n.lower()]]["id"]
        t = ord_i(n)
        if not t or not n[:1].isupper():
            return None
        kand = [k for k in self.kanon if passar(t, k["toks"]) and self.far_slas_ihop(n, k)]
        return kand[0]["id"] if len(kand) == 1 else None


def rakna_forekomster(kapitel, former):
    """Antal gånger något av namnen står i varje kapitel (hela ord, stor bokstav som i namnet)."""
    m = re.compile(r"\b(" + "|".join(re.escape(v) for v in sorted(former, key=len, reverse=True))
                   + r")(s)?\b")
    per_kap, per_form = {}, Counter()
    for kap in kapitel:
        hitt = m.findall("\n".join(kap["stycken"]))
        if hitt:
            per_kap[kap["id"]] = len(hitt)
            for h, _ in hitt:
                per_form[h] += 1
    return per_kap, per_form


def main():
    cfg = manus.las_config()
    kapitel = manus.las_json(manus.MANUS_JSON)
    resultat = las_bitar(cfg, kapitel)
    print("Slår ihop namn ...")
    reg = Personregister(resultat, egennamn_i_texten(kapitel), cfg.get("olika_personer", []))

    beskr = defaultdict(list)
    for _, svar in resultat:
        for p in svar["personer"]:
            pid = reg.hitta(p["namn"])
            if pid and p["beskrivning"].strip():
                beskr[pid].append(p["beskrivning"].strip())

    personer = {}
    for k in reg.kanon:
        per_kap, per_form = rakna_forekomster(kapitel, k["former"])
        totalt = sum(per_kap.values())
        if totalt == 0:
            continue
        # Visa den form som används mest (oftast förnamnet).
        visas = max(k["former"], key=lambda f: (per_form.get(f, 0), len(f)))
        personer[k["id"]] = {
            "id": k["id"],
            "namn": visas,
            "varianter": sorted(k["former"], key=lambda f: -per_form.get(f, 0)),
            "kapitel": per_kap,
            "totalt": totalt,
            "beskrivningar": beskr.get(k["id"], []),
        }

    # Relationer och händelser
    relationer = defaultdict(lambda: {"typer": Counter(), "kapitel": set()})
    handelser = []
    for kap, svar in resultat:
        for r in svar["relationer"]:
            a, b = reg.hitta(r["a"]), reg.hitta(r["b"])
            if not a or not b or a == b or a not in personer or b not in personer:
                continue
            nyckel = tuple(sorted((a, b)))
            relationer[nyckel]["typer"][r["typ"].strip().lower()] += 1
            relationer[nyckel]["kapitel"].add(kap["id"])
        for h in svar["handelser"]:
            inbl = sorted({reg.hitta(p) for p in h["personer"]} & set(personer))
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
