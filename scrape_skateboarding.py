#!/usr/bin/env python3
"""Agente Skateboarding – risultati di Park e Street (PDF ufficiali -> Notion) (scheda 92)

Versione 0.3 (28/12/2026) · fonti: PDF ufficiali di World Skate e dei Giochi; Street League trascritta a mano
0.3: Street League con le classifiche complete (cronometrista Rawmotion) e formato «csv-completo».
0.2: Street League e Olimpiadi giovanili; una classifica senza vincitore non si scrive.
---------------------------------------------------------------------------
Legge le classifiche ufficiali elencate in gare_skateboarding.csv e le scrive nel database Notion
«Agente Skateboarding»: UNA RIGA PER SKATER E PER GARA, con posizione, turno raggiunto e punteggio.

Solo le 4 prove olimpiche: Park e Street, uomini e donne. Fuori: Vert, Downhill, Slalom, Game of SKATE,
gare a squadre, categorie Junior.

gare_skateboarding.csv (punto e virgola) ha UNA RIGA PER CLASSIFICA:
    sigla;torneo;livello;data;disciplina;genere;formato;indirizzo;attiva
    formato «rawmotion»  classifica completa di World Skate («Full Results»)
    formato «giochi»     riepilogo dei Giochi: finalisti e poi eliminati
    formato «turni»      due PDF separati da uno spazio: prima la finale, poi la qualificazione
    formato «finale»     PDF con la sola finale
    formato «csv»        righe trascritte in integrazioni_skateboarding.csv (indirizzo = PDF o pagina
                         da cui vengono: NON viene aperto dall'agente); solo una parte degli skater
    formato «csv-completo» come «csv», ma con TUTTI gli skater: «Partenti» si compila (Street League)
    attiva «no»          la classifica non si legge (in attesa di una decisione)
Per una gara nuova basta aggiungere le sue righe a quel file, senza toccare il codice.

Regole:
- scrive SOLO righe nuove: non modifica e non cancella mai (regola 10 del README);
- una classifica che non supera i controlli del lettore NON viene scritta: il rapporto dice «DA CONTROLLARE»;
- tra una richiesta e l'altra aspetta 5 secondi; se un sito rifiuta, l'agente smette di chiederlo
  e NON cerca altre strade: si riprova un altro giorno;
- alla fine guarda l'elenco dei risultati di World Skate e segnala le gare nuove da aggiungere al CSV;
- non partiti (DNS): scritti con «Stato» e senza «Posizione»; chi si qualifica per un turno e poi non parte
  tiene la «Posizione» del PDF e ha anche lo «Stato»;
- russi neutrali (NIA e AIN nei PDF fino all'estate 2026) diventano RUS; SGP diventa SIN (codice CIO);
- «ID univoco» = SKB|<sigla>|<PARK o STREET>|<Men/Women>|<nome senza accenti, parole in ordine alfabetico>.
  Non va MAI cambiato, e nemmeno le sigle del CSV.

NON si leggono in automatico (scheda 92 §3): streetleague.com (le condizioni d'uso vietano gli script:
i risultati SLS si trascrivono a mano da live.rawmotion.com) e
wyldata.com, cioè il ranking WSR (il robots.txt vieta /api/).

Variabili (Secrets del repository): NOTION_TOKEN, NOTION_DATABASE_ID.
    In prova (DRY_RUN = true) possono mancare: l'agente legge i PDF e prepara solo il rapporto.
Variabili del workflow: DRY_RUN, DATA_INIZIO (AAAA-MM-GG), SOLO_GARA (sigla o parte del nome).
Risultati del lancio: rapporto_skateboarding.txt, prova_skateboarding.csv (punto e virgola, per Excel) e
pagine_da_controllare.txt (testo dei PDF non capiti: serve a Claude per correggere il lettore).
"""

import csv
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import requests

from lettore_skate import (ORDINE_FASI, PdfNonCapito, controlla, in_righe, leggi_giochi, leggi_rawmotion,
                           pagine_pdf, unisci_turni)

# ====================================================================== IMPOSTAZIONI
VERSIONE = "0.3"
CARTELLA = Path(".")
FILE_GARE = CARTELLA / "gare_skateboarding.csv"
FILE_INTEGRAZIONI = CARTELLA / "integrazioni_skateboarding.csv"
PAUSA = float(os.getenv("PAUSA", "").strip() or 5)      # secondi tra una richiesta e l'altra ai siti
PAUSA_NOTION = 0.35         # secondi tra una scrittura e l'altra su Notion
TEMPO_MAX_MINUTI = float(os.getenv("TEMPO_MAX_MINUTI", "").strip() or 110)


def valore_campo(nome, predefinito=""):
    """Legge un campo del workflow. Nel campo va scritto solo il valore; tolgo comunque
    «solo_gara =» e le virgolette (errore già capitato con altri agenti, README §5)."""
    v = os.getenv(nome, "") or ""
    v = re.sub(rf"^\s*{nome}\s*[:=]\s*", "", v, flags=re.I).strip().strip("'\"").strip()
    return v or predefinito


NOTION_TOKEN = os.getenv("NOTION_TOKEN", "").strip()
_grezzo = os.getenv("NOTION_DATABASE_ID", "").strip().replace("-", "")
_trovato = re.search(r"[0-9a-fA-F]{32}", _grezzo)      # accetta anche il link completo
DATABASE_ID = _trovato.group(0) if _trovato else _grezzo
DRY_RUN = valore_campo("DRY_RUN", "true").lower() != "false"
DATA_INIZIO = valore_campo("DATA_INIZIO", "2025-01-01")
SOLO_GARA = valore_campo("SOLO_GARA")

DISCIPLINE = ("Park", "Street")
GENERI = ("Men", "Women")
FORMATI = ("rawmotion", "giochi", "turni", "finale", "csv", "csv-completo")
LIVELLI = ["Giochi Olimpici", "Campionati del Mondo", "Olympic Qualifier Series", "Coppa del Mondo",
           "Street League", "Campionati continentali", "Giochi multisport"]

# Codici dei PDF diversi da quelli del CIO
CODICI = {"SGP": "SIN"}
NEUTRALI = {"AIN", "NIA", "ANA", "NEU"}
# Neutrali riconosciuti: i primi otto hanno RUS nei PDF dopo l'estate 2026, gli ultimi tre gareggiano nei
# campionati di San Pietroburgo. Gli altri restano AIN e il rapporto li segnala.
RUSSI = {"CHEPELEV GRIGORII", "CHIRVA PLATON", "EZHOV MAKSIM", "ALEXANDER GUSEV", "MOCHALKIN NIKITA", "SAVVA VOSTOKOV",
         "NAVALIKHINA VERA", "MARIIA OZHIGOVA", "EGOR GOLUBEV", "ANASTASIIA ANTONOVA", "STYROVA TATIANA"}

# Elenchi dei risultati di World Skate, per accorgersi delle gare nuove
ELENCHI = ["https://www.worldskate.org/skateboarding/results.html",
           "https://www.worldskate.org/skateboarding/results/category/672-continental-championships.html",
           "https://www.worldskate.org/results.html"]
ULTIMA_CATEGORIA = 1868      # numero più alto già esaminato (27/12/2026): i numeri più alti sono gare nuove

# Nomi ESATTI delle colonne del database (scheda 92 §7.1)
COLONNE = {
    "titolo": "Riga", "skater": "Skater", "noc": "NOC", "gender": "Gender", "specialita": "Specialità",
    "posizione": "Posizione", "stato": "Stato", "fase": "Fase raggiunta", "punteggio": "Punteggio",
    "partenti": "Partenti", "torneo": "Torneo", "livello": "Livello", "data": "Data",
    "fonte": "Fonte", "uid": "ID univoco",
}
NUMERI = ("posizione", "punteggio", "partenti")
TESTI = ("skater", "noc", "uid")
SCELTE = ("gender", "specialita", "stato", "fase", "torneo", "livello")

NOTION_HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Notion-Version": "2022-06-28",          # stessa versione degli altri agenti dei risultati
    "Content-Type": "application/json",
}

INIZIO_LANCIO = time.time()
righe_rapporto = []
sessione = requests.Session()
sessione.headers.update({
    # ci presentiamo per quello che siamo: un programma, con il link al progetto
    "User-Agent": f"agente-skateboarding-LA28/{VERSIONE} (+https://github.com/vier80/agente-skateboarding)",
})
richieste_fatte = 0
errori_sito = []
testi_da_controllare = []     # testo dei PDF non capiti, per pagine_da_controllare.txt
siti_chiusi = set()           # siti che ci hanno rifiutato: non li interrogo più in questo lancio


# ====================================================================== PICCOLI AIUTI
def log(testo=""):
    """Stampa nel log di GitHub e conserva la riga per il rapporto."""
    print(testo, flush=True)
    righe_rapporto.append(str(testo))


def minuti():
    return (time.time() - INIZIO_LANCIO) / 60


def pulisci(testo):
    """Toglie tabulazioni e spazi doppi."""
    return re.sub(r"\s+", " ", str(testo) if testo is not None else "").strip()


def chiave_nome(nome):
    """«MÜLLER Rocco» -> «MULLER ROCCO»: senza accenti e trattini, parole in ordine alfabetico."""
    s = unicodedata.normalize("NFKD", nome.replace("ı", "i").replace("Ø", "O").replace("ø", "o"))
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    return " ".join(sorted(re.findall(r"[A-Z0-9]+", s)))


RUSSI = {chiave_nome(n) for n in RUSSI}


# ====================================================================== LETTURA DEI SITI
def scarica(url):
    """Scarica un indirizzo. Restituisce i byte oppure None. Se il sito rifiuta (403, 429) o non risponde,
    non insisto più in questo lancio: aggirare un blocco non è compito di questo agente."""
    global richieste_fatte
    sito = url.split("/")[2]
    if sito in siti_chiusi:
        return None
    for tentativo in (1, 2):
        try:
            r = sessione.get(url, timeout=90)
            richieste_fatte += 1
            time.sleep(PAUSA)
        except requests.RequestException as e:
            if tentativo == 2:
                siti_chiusi.add(sito)
                errori_sito.append(f"{sito} non risponde ({type(e).__name__}): mi fermo con questo sito")
            else:
                time.sleep(30)
            continue
        if r.status_code == 200:
            return r.content
        if r.status_code >= 500 and tentativo == 1:
            time.sleep(30)
            continue
        errori_sito.append(f"{url}: HTTP {r.status_code}")
        if r.status_code in (403, 429):
            siti_chiusi.add(sito)
        return None
    return None


def scarica_pdf(url):
    """Le pagine di un PDF (pezzi di testo con la posizione)."""
    contenuto = scarica(url)
    if contenuto is None:
        raise PdfNonCapito("PDF non scaricato")
    if contenuto[:5] != b"%PDF-":
        raise PdfNonCapito("l'indirizzo non contiene un PDF (forse World Skate ha sostituito il file)")
    try:
        return pagine_pdf(contenuto)
    except Exception as e:                      # file rovinato: non deve fermare le altre classifiche
        raise PdfNonCapito(f"PDF illeggibile ({type(e).__name__})") from e


def righe_csv(g):
    """Una classifica trascritta in integrazioni_skateboarding.csv."""
    if not FILE_INTEGRAZIONI.exists():
        raise PdfNonCapito("manca integrazioni_skateboarding.csv")
    with open(FILE_INTEGRAZIONI, encoding="utf-8-sig", newline="") as f:
        return [{"posizione": int(x["posizione"]) if x["posizione"] else None, "stato": x["stato"] or None,
                 "nome": pulisci(x["skater"]), "noc": x["noc"], "fase": x["fase"] or None,
                 "punti": float(x["punteggio"]) if x["punteggio"] else None}
                for x in csv.DictReader(f, delimiter=";")
                if (x["sigla"], x["disciplina"], x["genere"]) == (g["sigla"], g["disciplina"], g["genere"])]


def elenco_gare():
    """Le classifiche di gare_skateboarding.csv, controllate."""
    if not FILE_GARE.exists():
        sys.exit("ERRORE: manca gare_skateboarding.csv nel repository.")
    with open(FILE_GARE, encoding="utf-8-sig", newline="") as f:
        gare = [{k: pulisci(v) for k, v in r.items()} for r in csv.DictReader(f, delimiter=";")]
    for g in gare:
        if (g["formato"] not in FORMATI or g["livello"] not in LIVELLI or g["disciplina"] not in DISCIPLINE
                or g["genere"] not in GENERI or "," in g["torneo"] or g["attiva"] not in ("si", "no")
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", g["data"])
                or len(g["indirizzo"].split()) != (2 if g["formato"] == "turni" else 1)):
            sys.exit(f"ERRORE: gare_skateboarding.csv, riga non valida: {';'.join(str(v) for v in g.values())}")
    chiavi = [(g["sigla"], g["disciplina"], g["genere"]) for g in gare]
    if len(set(chiavi)) != len(chiavi):
        sys.exit("ERRORE: gare_skateboarding.csv ha due volte la stessa classifica.")
    return [g for g in gare if not SOLO_GARA or SOLO_GARA.lower() == g["sigla"].lower()
            or SOLO_GARA.lower() in g["torneo"].lower()]


def leggi_classifica(g):
    """Righe pronte per Notion di una classifica, più le note per il rapporto. Solleva PdfNonCapito."""
    note, totale, pagine = [], None, []
    try:
        if g["formato"] in ("csv", "csv-completo"):
            grezze = righe_csv(g)
        elif g["formato"] == "rawmotion":
            pagine = scarica_pdf(g["indirizzo"])
            grezze, totale = leggi_rawmotion(pagine)
        elif g["formato"] == "turni":
            finale, qualificazione = (scarica_pdf(u) for u in g["indirizzo"].split())
            pagine = finale + qualificazione
            grezze = unisci_turni(leggi_giochi(finale, "Finale"), leggi_giochi(qualificazione, "Qualificazione"))
        else:
            pagine = scarica_pdf(g["indirizzo"])
            grezze = leggi_giochi(pagine, "Finale" if g["formato"] == "finale" else None)
        controlla(grezze, totale, note)
        if not any(r["posizione"] == 1 for r in grezze):      # PDF letto male: manca il vincitore
            raise PdfNonCapito("nessuno skater con la posizione 1")
    except PdfNonCapito:
        testi_da_controllare.extend((g["indirizzo"], n, "\n".join(in_righe(p))) for n, p in enumerate(pagine, 1))
        raise
    if g["formato"] == "finale":
        note.append("pubblicata solo la finale")
    partenti = sum(r["posizione"] is not None for r in grezze) if g["formato"] != "csv" else None
    if partenti is None:
        note.append(f"{len(grezze)} righe trascritte a mano (solo i finalisti): «Partenti» resta vuoto")
    if g["formato"] == "csv-completo":
        note.append(f"{len(grezze)} righe trascritte a mano, classifica completa")
    righe = []
    for r in grezze:
        noc = CODICI.get(r["noc"], r["noc"])
        if noc in NEUTRALI:
            noc = "RUS" if chiave_nome(r["nome"]) in RUSSI else "AIN"
            if noc == "AIN":
                note.append(f"neutrale senza paese: {r['nome']}")
        righe.append({
            "Riga": f"{r['nome']} · {g['disciplina']} · {g['torneo']}", "Skater": r["nome"], "NOC": noc,
            "Gender": g["genere"], "Specialità": g["disciplina"], "Posizione": r["posizione"], "Stato": r["stato"],
            "Fase raggiunta": r["fase"], "Punteggio": r["punti"], "Partenti": partenti, "Torneo": g["torneo"],
            "Livello": g["livello"], "Data": g["data"], "Fonte": g["indirizzo"].split()[0],
            "ID univoco": f"SKB|{g['sigla']}|{g['disciplina'].upper()}|{g['genere']}|{chiave_nome(r['nome'])}"})
    return righe, note


def gare_nuove():
    """Categorie di World Skate con un numero più alto di quelle già esaminate."""
    nuove = {}
    for url in ELENCHI:
        pagina = (scarica(url) or b"").decode("utf-8", "replace")
        for n, nome in re.findall(r"/results/category/(\d+)-([a-z0-9%-]+)", pagina, re.I):
            if int(n) > ULTIMA_CATEGORIA:
                nuove[int(n)] = nome
    return [f"{n} · {nome}" for n, nome in sorted(nuove.items())]


# ====================================================================== NOTION
class ErroreServer(RuntimeError):
    """Notion occupato o in errore: la scrittura potrebbe essere riuscita lo stesso."""


def notion(metodo, percorso, **kwargs):
    """Chiamata all'API di Notion. Le letture si riprovano da sole; le scritture (POST /pages) no,
    perché dopo un errore del server la riga potrebbe esserci già: decide crea_riga()."""
    scrittura = percorso == "/pages"
    r = None
    for tentativo in range(5):
        r = requests.request(metodo, "https://api.notion.com/v1" + percorso,
                             headers=NOTION_HEADERS, timeout=60, **kwargs)
        if r.status_code == 429 or (r.status_code >= 500 and not scrittura):
            time.sleep(float(r.headers.get("Retry-After", 2)) + tentativo)
            continue
        break
    if r.status_code >= 500:
        raise ErroreServer(f"Notion ha risposto {r.status_code}")
    if r.status_code == 404:
        raise RuntimeError("Notion non trova il database: aprilo, ••• → Connessioni, "
                           "aggiungi la connessione «Agente Squash».")
    if not r.ok:
        raise RuntimeError(f"Notion ha risposto {r.status_code}: {r.text[:400]}")
    return r.json()


def controlla_colonne():
    """Si ferma se nel database manca una colonna con il nome esatto della scheda 92."""
    props = notion("GET", f"/databases/{DATABASE_ID}")["properties"]
    mancanti = [c for c in COLONNE.values() if c not in props]
    if mancanti:
        sys.exit("ERRORE: nel database non trovo le colonne: " + ", ".join(mancanti)
                 + ". Colonne presenti: " + ", ".join(props))


LIMITE_NOTION = 10000   # una ricerca dell'API restituisce al massimo 10.000 righe (regola 11 del README)
PER_ID = {"property": COLONNE["uid"], "direction": "ascending"}
PER_CREAZIONE = {"timestamp": "created_time", "direction": "ascending"}


def righe_notion(filtro, ordine):
    """Tutte le righe di una ricerca, pagina per pagina: (ID univoco, nome dello skater)."""
    n, cursore = 0, None
    while True:
        corpo = {"page_size": 100, "filter": filtro, "sorts": [ordine]}
        if cursore:
            corpo["start_cursor"] = cursore
        dati = notion("POST", f"/databases/{DATABASE_ID}/query", json=corpo)
        for pagina in dati["results"]:
            n += 1
            valori = []
            for k in ("uid", "skater"):
                parti = (pagina["properties"].get(COLONNE[k]) or {}).get("rich_text") or []
                valori.append("".join(x.get("plain_text", "") for x in parti))
            yield tuple(valori)
        if not dati.get("has_more"):
            break
        cursore = dati["next_cursor"]
    if n >= LIMITE_NOTION:
        sys.exit(f"ERRORE: una lettura ha {n} righe, il limite di Notion. Va divisa ancora.")


def gia_in_notion():
    """Legge le righe già scritte a blocchi (Livello × Gender), ogni blocco DUE volte in due ordini
    diversi: Notion a volte nasconde qualche riga e quali dipende dall'ordine (README, regola 12)."""
    ids = set()
    for livello in LIVELLI:
        for gender in GENERI:
            filtro = {"and": [{"property": COLONNE["livello"], "select": {"equals": livello}},
                              {"property": COLONNE["gender"], "select": {"equals": gender}}]}
            for ordine in (PER_ID, PER_CREAZIONE):
                ids.update(uid for uid, _ in righe_notion(filtro, ordine))
    ids.discard("")
    return ids


def classifica_di(r):
    """Inizio dell'ID univoco, uguale per tutte le righe della stessa classifica."""
    return "|".join(r["ID univoco"].split("|")[:4]) + "|"


def crea_riga(r):
    """Scrive una riga nuova (non modifica e non cancella mai righe esistenti)."""
    props = {COLONNE["titolo"]: {"title": [{"text": {"content": r[COLONNE["titolo"]][:2000]}}]},
             COLONNE["data"]: {"date": {"start": r[COLONNE["data"]]}},
             COLONNE["fonte"]: {"url": r[COLONNE["fonte"]] or None}}
    for k in TESTI:
        v = r[COLONNE[k]]
        props[COLONNE[k]] = {"rich_text": [{"text": {"content": str(v)[:2000]}}] if v else []}
    for k in SCELTE:
        v = r[COLONNE[k]]
        props[COLONNE[k]] = {"select": {"name": str(v).replace(",", " ")[:100]} if v else None}
    for k in NUMERI:
        props[COLONNE[k]] = {"number": r[COLONNE[k]]}
    for tentativo in range(1, 5):
        try:
            notion("POST", "/pages", json={"parent": {"database_id": DATABASE_ID}, "properties": props})
            return
        except (ErroreServer, requests.ConnectionError, requests.Timeout) as e:
            time.sleep(5 * tentativo)
            filtro = {"property": COLONNE["uid"], "rich_text": {"equals": r["ID univoco"]}}
            if any(True for _ in righe_notion(filtro, PER_CREAZIONE)):
                return                                         # era stata scritta lo stesso
            if tentativo == 4:
                raise RuntimeError(f"riga non scritta dopo 4 tentativi: {e}") from e


SOGLIA_NASCOSTE = 5     # se a una classifica già scritta mancano così poche righe, forse Notion le nasconde


def segna_esiti(righe, ids, visti, a_mano=False):
    """Decide per ogni riga se è nuova, già scritta, ripetuta o da controllare.
    a_mano: classifica trascritta nel CSV, dove si possono aggiungere pochi skater a una gara già scritta."""
    for prefisso in dict.fromkeys(classifica_di(r) for r in righe):
        blocco = [r for r in righe if classifica_di(r) == prefisso]
        if ids and any(r["ID univoco"] not in ids for r in blocco):
            # ultimo controllo prima di scrivere: rileggo solo questa classifica
            filtro = {"property": COLONNE["uid"], "rich_text": {"starts_with": prefisso}}
            ids.update(uid for uid, _ in righe_notion(filtro, PER_CREAZIONE))
        for r in blocco:
            uid = r["ID univoco"]
            visti[uid] += 1
            if visti[uid] > 1:
                r["Esito"] = "ripetuta nel lancio (non scritta)"
            elif uid in ids:
                r["Esito"] = "già in Notion"
            else:
                r["Esito"] = "nuova"
        nuove = [r for r in blocco if r["Esito"] == "nuova"]
        if any(r["Esito"] == "già in Notion" for r in blocco) and 0 < len(nuove) <= SOGLIA_NASCOSTE:
            for r in nuove:
                if not a_mano:
                    r["Esito"] = "da controllare (non scritta)"
                    continue
                # aggiunta voluta nel CSV: cerco proprio quell'ID, due volte, prima di considerarla nuova
                filtro = {"property": COLONNE["uid"], "rich_text": {"equals": r["ID univoco"]}}
                if any(any(True for _ in righe_notion(filtro, ordine)) for ordine in (PER_CREAZIONE, PER_ID)):
                    r["Esito"] = "già in Notion"


# ====================================================================== GIRO COMPLETO
COLONNE_CSV = ["ID univoco", "Torneo", "Livello", "Data", "Gender", "Specialità", "Posizione", "Stato", "Skater",
               "NOC", "Fase raggiunta", "Punteggio", "Partenti", "Fonte", "Esito"]


def main():
    log(f"Agente Skateboarding {VERSIONE} · {datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC · "
        f"{'PROVA (non scrive su Notion)' if DRY_RUN else 'LANCIO VERO'} · dal {DATA_INIZIO}"
        + (f" · solo gara «{SOLO_GARA}»" if SOLO_GARA else ""))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", DATA_INIZIO):
        sys.exit(f"ERRORE: DATA_INIZIO deve essere AAAA-MM-GG (ho ricevuto «{DATA_INIZIO}»).")

    # 1. Notion: controllo delle colonne e lettura delle righe già scritte
    ids = set()
    if NOTION_TOKEN and DATABASE_ID:
        controlla_colonne()
        ids = gia_in_notion()
        log(f"Righe già in Notion: {len(ids):,}")
    elif not DRY_RUN:
        sys.exit("ERRORE: mancano NOTION_TOKEN o NOTION_DATABASE_ID (Secrets del repository).")
    else:
        log("Notion non letto (prova senza Secrets): tutte le righe risultano nuove.")

    # 2. Elenco delle classifiche
    gare = [g for g in elenco_gare() if g["data"] >= DATA_INIZIO]
    spente = [g for g in gare if g["attiva"] == "no"]
    gare = [g for g in gare if g["attiva"] == "si"]
    log(f"Classifiche da leggere: {len(gare)} · non attive: {len(spente)}\n")
    if not gare:
        log("Nessuna gara scelta: controlla SOLO_GARA e la colonna «attiva».")

    tutte, visti, scritte, errori_notion, fermato, aperte = [], Counter(), 0, 0, False, []

    # 3. Lettura delle classifiche e scrittura delle righe nuove
    for g in gare:
        if minuti() > TEMPO_MAX_MINUTI:
            log(f"\n⏱ Limite di {TEMPO_MAX_MINUTI:.0f} minuti: mi fermo, il prossimo lancio riprende da qui.")
            fermato = True
            break
        titolo = f"{g['torneo']} · {g['disciplina']} {g['genere']}"
        try:
            righe, note = leggi_classifica(g)
        except PdfNonCapito as e:
            aperte.append(f"{titolo}: {e} · {g['indirizzo']}")
            log(f"· {titolo}: DA CONTROLLARE, non scritta ({e})")
            continue
        segna_esiti(righe, ids, visti, a_mano=g["formato"] == "csv-completo")
        if not DRY_RUN:
            for r in righe:
                if r["Esito"] != "nuova":
                    continue
                try:
                    crea_riga(r)
                    scritte += 1
                    r["Esito"] = "scritta"
                    time.sleep(PAUSA_NOTION)
                except (RuntimeError, requests.RequestException) as e:
                    errori_notion += 1
                    r["Esito"] = f"ERRORE: {e}"[:200]
                    log(f"      Errore Notion: {e}")
        tutte.extend(righe)
        log(f"· {titolo}: {len(righe)} righe, nuove {sum(r['Esito'] in ('nuova', 'scritta') for r in righe)} · "
            + ", ".join(f"{r['Skater']} {r['Punteggio']}" for r in righe if (r["Posizione"] or 99) <= 3))
        for n in note:
            log(f"    nota: {n}")

    # 4. Gare nuove sul sito di World Skate
    nuove = gare_nuove() if not SOLO_GARA else []

    # 5. Rapporto
    with open(CARTELLA / "prova_skateboarding.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE_CSV, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(tutte)

    def conta(chiave):
        return " · ".join(f"{k} {v:,}" for k, v in Counter(r[chiave] for r in tutte if r[chiave]).most_common())

    log("\n" + "=" * 70)
    log(f"Gare con risultati: {len({r['Torneo'] for r in tutte})} · classifiche: {len({classifica_di(r) for r in tutte})}"
        f" su {len(gare)} · righe: {len(tutte):,} · nuove: {sum(r['Esito'] in ('nuova', 'scritta') for r in tutte):,}"
        f" · scritte: {scritte:,} · errori Notion: {errori_notion}")
    log(f"Per livello: {conta('Livello')}")
    log(f"Per genere: {conta('Gender')}")
    log(f"Per specialità: {conta('Specialità')}")
    log("Per turno raggiunto: " + " · ".join(f"{f} {sum(r['Fase raggiunta'] == f for r in tutte)}" for f in ORDINE_FASI))
    log(f"Stati: {conta('Stato') or 'nessuno'}")
    log(f"Righe con Posizione 1: {sum(r['Posizione'] == 1 for r in tutte)} (una per classifica, salvo parità)")
    log(f"Nomi diversi: {len({(r['Gender'], chiave_nome(r['Skater'])) for r in tutte})}")
    log(f"ID univoci ripetuti nel lancio: {sum(v > 1 for v in visti.values())} (deve essere 0)")
    strane = [r for r in tutte if r["Esito"] == "da controllare (non scritta)"]
    log(f"Righe da controllare (non scritte): {len(strane)}")
    for r in strane:
        log(f"  ⚠ {r['Riga']}")
    log(f"Classifiche DA CONTROLLARE (non scritte): {len(aperte)}")
    for a in aperte:
        log(f"  ⚠ {a}")
    log(f"Classifiche non attive nel CSV: {len(spente)}")
    for g in spente:
        log(f"  – {g['torneo']} · {g['disciplina']} {g['genere']}")
    if not SOLO_GARA:
        log(f"Categorie nuove su World Skate da esaminare: {len(nuove)}")
        for n in nuove:
            log(f"  ★ {n}")
    italiani = [r for r in tutte if r["NOC"] == "ITA" and r["Posizione"]]
    log(f"Italia: {len(italiani)} righe con posizione · migliori piazzamenti:")
    for r in sorted(italiani, key=lambda x: (x["Posizione"], x["Data"]))[:15]:
        log(f"  {r['Posizione']}° su {r['Partenti']} · {r['Skater']} · {r['Specialità']} · {r['Torneo']}")
    log(f"Richieste ai siti: {richieste_fatte} · errori dei siti: {len(errori_sito)}")
    for e in errori_sito[:20]:
        log(f"  ✗ {e}")
    log(f"Durata: {minuti():.1f} minuti" + (" (fermato per il limite di tempo)" if fermato else ""))


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if isinstance(e.code, str):      # errore spiegato a parole: lo metto anche nel rapporto
            log(e.code)
            e.code = 1
        raise
    finally:
        (CARTELLA / "rapporto_skateboarding.txt").write_text("\n".join(righe_rapporto) + "\n", encoding="utf-8")
        (CARTELLA / "pagine_da_controllare.txt").write_text(
            "\n".join(f"##### {url} · pagina {n}\n{testo}\n" for url, n, testo in testi_da_controllare)
            or "Nessuna pagina da controllare.\n", encoding="utf-8")
    # lancio «rosso» su GitHub se c'è qualcosa da guardare nel rapporto
    if errori_sito or any("Errore Notion" in r for r in righe_rapporto):
        sys.exit(1)
