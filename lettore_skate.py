#!/usr/bin/env python3
"""Lettore dei PDF ufficiali dei risultati dello skateboard (scheda 92) · versione 0.1 (27/12/2026)
---------------------------------------------------------------------------
Due famiglie di PDF:
    «rawmotion»  classifica completa delle gare World Skate («Full Results»: Coppa del Mondo WST e Mondiali).
                 Una riga per skater: posto, cognome, nome, nazione, (città), turno raggiunto, punteggio.
    «giochi»     riepilogo dei Giochi (Asiatici, Sudamericani, Centroamericani, Mediterraneo, Giovanili):
                 posto, nome, nazione, punti di ogni prova, totale; prima i finalisti, poi gli eliminati.

Il testo di un PDF esce in disordine: per questo il lettore usa la POSIZIONE di ogni pezzo sulla pagina
(x = distanza da sinistra, y = altezza) e ricostruisce le righe della tabella.

Questo file legge soltanto: non scarica niente e non conosce Notion.
Se qualcosa non torna solleva PdfNonCapito: meglio una classifica non scritta che una classifica sbagliata.
"""

import re
from io import BytesIO

STATI = ("DNS", "DNF", "DSQ")
# Sigla del turno nel PDF -> «Fase raggiunta» in Notion
FASI = {"F": "Finale", "SF": "Semifinale", "QF": "Quarti di finale", "OQ": "Qualificazione", "OPEN": "Qualificazione"}
ORDINE_FASI = ["Finale", "Semifinale", "Quarti di finale", "Qualificazione"]
NUMERO = re.compile(r"^\*?\d{1,3}\.\d{2}$")          # «182.29»; l'asterisco segnala una parità


class PdfNonCapito(ValueError):
    """Il PDF non ha la forma attesa."""


# ---------------------------------------------------------------- pezzi di testo con la posizione
def pagine_pdf(contenuto):
    """Per ogni pagina, l'elenco dei pezzi (x, y, testo). contenuto = i byte del file."""
    from pypdf import PdfReader
    pagine = []
    for pagina in PdfReader(BytesIO(contenuto)).pages:
        pezzi = []

        def raccogli(testo, cm, tm, _font, _corpo):
            if testo.strip():
                pezzi.append((tm[4] * cm[0] + cm[4], tm[5] * cm[3] + cm[5], ripara(testo)))
        pagina.extract_text(visitor_text=raccogli)
        pagine.append(pezzi)
    return pagine


def ripara(testo):
    """Nei PDF di alcuni Giochi la R esce come carattere di controllo e la u come punto e virgola
    («CO\\x18TES Jos;e» = «CORTES Josue»)."""
    return re.sub(r"\s+", " ", testo.replace("\x18", "R").replace(";", "u")).strip()


def in_righe(pezzi, tolleranza=3):
    """Unisce i pezzi alla stessa altezza: una stringa per riga, dall'alto in basso, da sinistra a destra."""
    righe = []
    for x, y, t in sorted(pezzi, key=lambda p: -p[1]):
        if righe and abs(righe[-1][0] - y) <= tolleranza:
            righe[-1][1].append((x, t))
        else:
            righe.append([y, [(x, t)]])
    return [" ".join(t for _, t in sorted(r[1], key=lambda p: p[0])) for r in righe]


def numero(t):
    return float(t.lstrip("*"))


# ---------------------------------------------------------------- PDF di World Skate (Rawmotion)
def leggi_rawmotion(pagine):
    """Restituisce (righe, totale dichiarato dal PDF)."""
    righe, totale = [], None
    for n_pagina, pezzi in enumerate(pagine, 1):
        testa = next((p for p in pezzi if p[2] == "Rank" or p[2].startswith("Rank ")), None)
        nazione = next((p for p in pezzi if p[2].startswith("Nationality")), None)
        if not testa or not nazione:
            raise PdfNonCapito(f"pagina {n_pagina}: manca l'intestazione della tabella")
        x_noc = nazione[0]
        con_bib = any("BIB" in p[2] for p in pezzi)                      # c'è la colonna del pettorale (non serve)
        fine = max([p[1] for p in pezzi if p[1] < testa[1] and re.match(r"Total Riders|Copyright", p[2])], default=0)
        t = " ".join(in_righe([p for p in pezzi if p[1] <= fine + 2]))
        m = re.search(r"Total Riders:\s*(\d[\d ]*?)(?=\s*(?:Copyright|\d\d\.\d\d\.|Page|$))", t)
        if m:
            totale = int(m.group(1).replace(" ", ""))
        corpo = stacca([p for p in pezzi if fine + 2 < p[1] < testa[1] - 5], x_noc, con_bib)
        # ogni skater ha UN pezzo che comincia con la sigla della nazione, nella sua colonna: è l'àncora della riga
        ancore = sorted([p for p in corpo if x_noc - 12 <= p[0] <= x_noc + 32 and re.match(r"[A-Z]{3}(\s|$)", p[2])],
                        key=lambda p: -p[1])
        for i, a in enumerate(ancore):
            # i nomi lunghi vanno a capo verso il BASSO: la riga va dalla sua àncora a quella dopo
            alto, basso = a[1] + 5, ancore[i + 1][1] + 5 if i + 1 < len(ancore) else fine
            riga = sorted([p for p in corpo if basso <= p[1] < alto and p is not a], key=lambda p: (round(p[0]), -p[1]))
            righe.append(riga_rawmotion(a, riga, x_noc, con_bib))
    return righe, totale


def stacca(pezzi, x_noc, con_bib):
    """In alcune pagine pypdf incolla due colonne: «14.23RUS Moscow OQ2009», «GUSEV Alexander36» (36 = pettorale)."""
    fuori = []
    for x, y, t in pezzi:
        m = re.match(r"^(\d{1,3}\.\d{2}|DNS|DNF|DSQ)([A-Z]{3}(?:\s.*)?)$", t)
        if m:
            fuori += [(x, y, m.group(1)), (x_noc + 10, y, m.group(2))]
        elif con_bib and x < x_noc - 12 and re.search(r"[^\W\d]\d{1,3}$", t):
            fuori.append((x, y, re.sub(r"\d{1,3}$", "", t)))
        else:
            fuori.append((x, y, t))
    return [(x, y, re.sub(r"\b(F|SF|QF|OQ|Open)((?:19|20)\d\d)$", r"\1 \2", t)) for x, y, t in fuori]


def riga_rawmotion(ancora, altri, x_noc, con_bib):
    parole = ancora[2].split()
    noc, resto = parole[0], parole[1:]
    sinistra = [p for p in altri if p[0] < x_noc - 12]
    destra = resto + [w for p in altri if p[0] >= x_noc - 12 for w in p[2].split()]
    posto, stato, nome = None, None, []
    for _, y, testo in sinistra:
        if con_bib and testo.isdigit() and not nome and (posto or stato):
            continue                                                    # pettorale
        if nome and testo == nome[-1] and y < ancora[1] - 5:
            continue                                                    # nome ripetuto a capo («João» / «João»)
        for w in testo.split():
            if not nome and posto is None and stato is None and (w.isdigit() or w in STATI):
                posto, stato = (int(w), None) if w.isdigit() else (None, w)
            else:
                nome.append(w)
    fasi = [w for w in destra if w.upper() in FASI]
    punti = [w for w in destra if NUMERO.match(w)]
    # chi si qualifica per un turno e poi non parte ha il posto, il turno e «DNS» al posto dei punti:
    # è classificato, quindi tiene «Posizione» e ha anche lo «Stato»
    stato = stato or next((w for w in destra if w in STATI), None)
    if not nome or (posto is None and stato is None) or (posto and not (fasi and (punti or stato))):
        raise PdfNonCapito(f"riga non capita: {[p[2] for p in altri]} + {ancora[2]}")
    return {"posizione": posto, "stato": stato, "nome": " ".join(nome), "noc": noc,
            "fase": FASI[fasi[-1].upper()] if posto else None,
            "punti": numero(punti[-1]) if posto and punti else None}


# ---------------------------------------------------------------- PDF dei Giochi
RIGA_GIOCHI = re.compile(r"^(\d{1,3}|DNS|DNF|DSQ)\s+(\S.*?)\s+([A-Z]{3})(?=\s+[\d*-]|\s*$)(?:\s+(.*))?$")


def leggi_giochi(pagine, fase=None):
    """fase = turno di tutta la pagina, quando il PDF è di un turno solo; altrimenti lo dicono i titoletti."""
    righe, corrente = [], fase
    for pezzi in pagine:
        for testo in in_righe(pezzi):
            m = re.match(r"^(?:Results )?(?:From )?(Final|Semi ?Final|Prelims|Heats)\b\s*(?=\d|$)", testo, re.I) if fase is None else None
            if m:
                corrente = {"final": "Finale", "semi final": "Semifinale", "semifinal": "Semifinale"}.get(
                    m.group(1).lower(), "Qualificazione")
                testo = testo[m.end():].strip()
            m = RIGA_GIOCHI.match(testo)
            if not m:
                continue
            posto, nome, noc, coda = m.groups()
            nome = re.sub(r"\s+-\s+", "-", nome)                          # «KU Yong - yan» -> «KU Yong-yan»
            numeri = [w for w in (coda or "").split() if NUMERO.match(w)]
            if posto in STATI:
                righe.append({"posizione": None, "stato": posto, "nome": nome, "noc": noc, "fase": None, "punti": None})
            elif numeri:                                               # il totale è l'ultimo numero a destra
                righe.append({"posizione": int(posto), "stato": None, "nome": nome, "noc": noc,
                              "fase": corrente, "punti": numero(numeri[-1])})
    return righe


# ---------------------------------------------------------------- controlli
def controlla(righe, totale=None, note=None):
    """Solleva PdfNonCapito se la classifica non è coerente. Le stranezze innocue finiscono in «note»."""
    note = note if note is not None else []
    if not righe:
        raise PdfNonCapito("nessuna riga trovata")
    classificati = [r for r in righe if r["posizione"]]
    # «Total Riders» di solito conta anche chi non è partito; nel Park di Asunción 2026 uomini conta solo i classificati
    if totale is not None and totale not in (len(righe), len(classificati)):
        raise PdfNonCapito(f"il PDF dichiara {totale} skater, lette {len(righe)} righe")
    posti = [r["posizione"] for r in classificati]
    prima, saltati = 0, 0
    for i, p in enumerate(posti, 1):                                    # 1 2 3 3 5: le parità sono ammesse
        if p not in (i + saltati, prima):
            # un posto saltato si accetta solo se il numero di skater dichiarato dal PDF torna lo stesso
            if totale is None or p <= prima:
                raise PdfNonCapito(f"posti non consecutivi: dopo il {prima} c'è il {p}")
            note.append(f"nel PDF dopo il posto {prima} c'è il {p}")
            saltati = p - i
        prima = p
    for a, b in zip(classificati, classificati[1:]):
        if a["fase"] is None or b["fase"] is None:
            raise PdfNonCapito(f"turno mancante: {b['nome']}")
        ia, ib = ORDINE_FASI.index(a["fase"]), ORDINE_FASI.index(b["fase"])
        if ib < ia:
            raise PdfNonCapito(f"turni in disordine: {b['nome']}")
        if ia == ib and None not in (a["punti"], b["punti"]) and b["punti"] > a["punti"]:
            raise PdfNonCapito(f"punteggi non decrescenti: {a['nome']} {a['punti']}, {b['nome']} {b['punti']}")
    chiavi = [(r["nome"].upper(), r["noc"]) for r in righe]
    doppi = {c for c in chiavi if chiavi.count(c) > 1}
    if doppi:
        raise PdfNonCapito(f"skater ripetuto: {doppi}")
    return righe


def unisci_turni(finale, qualificazione):
    """Finale e qualificazione in due PDF: prima i finalisti, poi gli altri con i posti della qualificazione."""
    dentro = {(r["nome"].upper(), r["noc"]) for r in finale}
    return finale + [r for r in qualificazione if (r["nome"].upper(), r["noc"]) not in dentro]
