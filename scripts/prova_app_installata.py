"""`make prova-app`: apre l'app installata senza audio, la controlla e la richiude.

Controlla con il server vero dell'app (la stessa che apre l'utente): motore attivo, album
con copertina, brani adaptive, un brano che arriva a «suona», una scheda con la forma d'onda,
una playlist di prova creata ed eliminata; salva gli screenshot; chiude l'app come Cmd+Q e
verifica che anche Pd si sia chiuso. Uso: `make prova-app` (screenshot in /tmp/prova-app).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

from installa_app import INSTALLATA, app_aperta, chiudi_app, istanze, richiedi_app_chiusa
from playwright.sync_api import Locator, Page, Route, expect, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from scelta_schede import schede_di_prova

logger = logging.getLogger("prova_app")

ATTESA_AVVIO_S = 30
ATTESA_S = 15
# playlist create dalla prova e non ancora eliminate
PROVA_PLAYLIST: set[str] = set()

Esito = tuple[str, bool, str]


def pid_app() -> int | None:
    """Il processo dell'app installata, non di altre copie."""
    return next((pid for pid, pacchetto in istanze().items() if pacchetto == INSTALLATA), None)


def porta_di(pid: int) -> int | None:
    """La porta su cui ascolta il server dentro l'app (la sceglie il sistema all'avvio)."""
    uscita = subprocess.run(
        ["lsof", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN", "-nP", "-Fn"],
        capture_output=True,
        text=True,
    ).stdout
    porte = [int(r.rsplit(":", 1)[1]) for r in uscita.splitlines() if r.startswith("n127.0.0.1:")]
    return porte[0] if porte else None


def leggi(url: str, attesa_s: float = 5) -> object:
    with urllib.request.urlopen(url, timeout=attesa_s) as risposta:
        return json.load(risposta)


def aspetta_server() -> tuple[int, str]:
    scadenza = time.monotonic() + ATTESA_AVVIO_S
    while time.monotonic() < scadenza:
        pid = pid_app()
        porta = porta_di(pid) if pid else None
        if pid and porta:
            base = f"http://127.0.0.1:{porta}"
            try:
                # il server risponde subito; la libreria arriva quando finisce la scansione
                if leggi(f"{base}/api/lettore").get("libreria_pronta"):  # type: ignore[union-attr]
                    return pid, base
            except OSError:
                pass
        time.sleep(0.5)
    raise RuntimeError(
        f"libreria non pronta entro {ATTESA_AVVIO_S} s: macOS chiede il permesso per Apple Music?"
    )


def pd_dell_app() -> list[str]:
    uscita = subprocess.run(
        ["pgrep", "-fl", f"{INSTALLATA}/Contents/Frameworks/engine"], capture_output=True, text=True
    ).stdout
    return [r for r in uscita.splitlines() if r.strip()]


def pd_in_uso() -> str:
    """Il percorso del Pd avviato dall'app: deve essere quello dentro il pacchetto."""
    uscita = subprocess.run(["pgrep", "-fl", "--", "-nogui"], capture_output=True, text=True).stdout
    # solo l'app installata: un'altra copia aperta (dist/ di un worktree) non conta
    patch = f"{INSTALLATA}/Contents/Frameworks/engine"
    righe = [r for r in uscita.splitlines() if patch in r]
    return righe[0].split()[1] if righe else ""


def prova_suona(pagina: Page, cartella: Path) -> Esito:
    """Doppio clic sul primo brano: il lettore deve arrivare a «suona» (senza audio)."""
    pagina.get_by_role("button", name="Brani", exact=True).click()
    pagina.locator(".elenco-brani .riga:not(.testa)").first.dblclick()
    try:
        pagina.get_by_role("button", name="Pausa").wait_for(timeout=ATTESA_S * 1000)
    except PlaywrightTimeout:
        stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
        return ("brano che suona", False, f"fermo su {stato['trasporto']}: {stato['errore']}")
    finally:
        pagina.screenshot(path=cartella / "suona.png")
    pagina.get_by_role("button", name="Pausa").click()
    return ("brano che suona", True, "play e pausa")


def prova_scheda(pagina: Page, cartella: Path, adaptive: list[str]) -> Esito:
    """Apre la scheda di un brano adaptive dal menu e aspetta la forma d'onda."""
    if not adaptive:
        return ("scheda", False, "nessun brano con scheda")
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=adaptive[0]).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
    except PlaywrightTimeout:
        return ("scheda", False, f"forma d'onda di {adaptive[0]} non comparsa")
    finally:
        pagina.screenshot(path=cartella / "scheda.png")
    # il play di ogni sezione sta nella prima cella, accanto al nome; la riga della fine non ne ha
    righe = pagina.locator("table.sezioni-editor tbody tr:not(.avanzate):not(.fine)")
    fuori = righe.locator("td.azioni button[aria-label^='Ascolta']").count()
    accanto = righe.locator("td:first-child button.ascolta-sezione").count()
    pagina.locator("table.sezioni-editor").screenshot(path=cartella / "sezioni-editor.png")
    pagina.get_by_role("button", name="Chiudi").click()
    if fuori or accanto != righe.count():
        return ("scheda", False, f"play delle sezioni: {accanto} accanto al nome, {fuori} in fondo")
    return ("scheda", True, f"{adaptive[0]}, play accanto al nome in {accanto} sezioni")


def prova_anteprima(pagina: Page, cartella: Path, brani: list[dict]) -> Esito:
    """Nella pagina Brani ogni brano con scheda mostra i box delle sezioni: larghi quanto il nome,
    che si legge intero, grandi abbastanza da colpirli, tutti dentro la colonna Titolo (vanno a
    capo, anche con 10 o più sezioni) e mai sopra l'album."""
    pagina.get_by_role("button", name="Brani", exact=True).click()
    pagina.locator(".elenco-brani .riga:not(.testa)").first.wait_for(timeout=ATTESA_S * 1000)
    pagina.screenshot(path=cartella / "anteprima.png")
    righe = pagina.evaluate(
        """[...document.querySelectorAll('.elenco-brani .riga:not(.testa)')].map(r => {
            const box = [...r.querySelectorAll('.anteprima-sezioni .box')]
            const cella = r.querySelector('.titolo-cella').getBoundingClientRect()
            const album = r.children[2].getBoundingClientRect()
            return {
                titolo: r.querySelector('.titolo-testo .titolo')?.firstChild?.textContent ?? '',
                nomi: box.map(b => b.title),
                minima: Math.min(...box.map(b => b.getBoundingClientRect().width)),
                bassa: Math.min(...box.map(b => b.getBoundingClientRect().height)),
                // oltre il tetto (9rem) un nome finisce in puntini: voluto, contano i nomi normali
                tagliati: box
                    .filter(b => b.title.length <= 14 && b.scrollWidth > b.clientWidth)
                    .map(b => b.title),
                destra: Math.max(0, ...box.map(b => b.getBoundingClientRect().right)),
                limite: album.width > 0 ? Math.min(cella.right, album.left) : cella.right,
            }
        })"""
    )
    # due brani possono avere lo stesso titolo (un doppione nella libreria Musica): basta che una
    # delle righe con quel titolo abbia le sezioni attese
    vista: dict[str, list[dict]] = {}
    for r in righe:
        vista.setdefault(r["titolo"], []).append(r)
    errori = []
    for b in brani:
        omonime = vista.get(b["titolo"], [])
        riga = next((r for r in omonime if r["nomi"] == b["sezioni"]), None)
        if not omonime:
            errori.append(f"{b['titolo']}: riga assente")
        elif riga is None:
            trovate = [r["nomi"] for r in omonime]
            errori.append(f"{b['titolo']}: {trovate} invece di {b['sezioni']}")
        elif riga["tagliati"]:
            errori.append(f"{b['titolo']}: nomi tagliati {riga['tagliati']}")
        elif riga["nomi"] and (riga["minima"] < 40 or riga["bassa"] < 24):
            errori.append(
                f"{b['titolo']}: box troppo piccoli per un clic al volo "
                f"({riga['minima']:.0f}×{riga['bassa']:.0f} px)"
            )
        elif riga["destra"] > riga["limite"] + 0.5:
            errori.append(
                f"{b['titolo']}: box fino a {riga['destra']:.0f} px, oltre la colonna Titolo "
                f"({riga['limite']:.0f} px)"
            )
    con_box = sum(1 for r in righe if r["nomi"])
    attesi = sum(1 for b in brani if b["sezioni"])
    if con_box != attesi:
        errori.append(f"{con_box} righe con striscia, attese {attesi}")
    return ("anteprima sezioni", not errori, "; ".join(errori) or f"{attesi} brani con striscia")


def pausa_barra(pagina: Page) -> Locator:
    """«Pausa» della barra del lettore: con l'editor aperto ce n'è un'altra, quella dell'editor."""
    return pagina.locator(".player-bar").get_by_role("button", name="Pausa")


def alza_striscia(pagina: Page) -> None:
    """Scorre la pagina dell'editor: la riga di aiuto resta incollata in basso e, mostrando la
    frase della striscia delle battute, si allunga fin sopra la striscia stessa, che non si
    lascia più premere (sulla striscia a 1400×860 il puntatore passa da lei alla riga, a ogni
    mossa). Un po' più in alto la striscia sta libera."""
    pagina.locator(".contenuto").evaluate("e => e.scrollBy(0, 200)")


def aspetta_stato(pagina: Page, condizione: str, attesa_s: float = ATTESA_S) -> dict | None:
    """Interroga /api/lettore finché `condizione` (JS su `s`) è vera; None allo scadere."""
    scadenza = time.monotonic() + attesa_s
    while time.monotonic() < scadenza:
        stato = pagina.evaluate(
            f"fetch('/api/lettore').then(r => r.json()).then(s => ({condizione}) ? s : null)"
        )
        if stato:
            return stato
        time.sleep(0.2)
    return None


def riassunto(stato: dict) -> str:
    """Lo stato del lettore in una riga, per capire una prova fallita senza riaprire l'app."""
    chiavi = (
        "trasporto",
        "modalita",
        "sezione",
        "in_attesa",
        "passaggio",
        "posizione_s",
        "errore",
    )
    return ", ".join(f"{k}={stato.get(k)}" for k in chiavi)


def prova_sezioni(pagina: Page, cartella: Path, adaptive: list[dict]) -> Esito:
    """Per ogni brano con scheda, dalla barra del lettore: ogni sezione e poi ritorno alla prima.

    Su tutti i brani, perché i confini delle schede vere (90.5504… s) non sono tondi.
    """
    pagina.evaluate(
        "fetch('/api/lettore/modalita', {method: 'POST', headers: "
        "{'Content-Type': 'application/json'}, body: '{\"modalita\": \"adaptive\"}'})"
    )
    sezioni = pagina.get_by_role("group", name="Sezioni del brano").get_by_role("button")
    for brano in adaptive:
        pagina.evaluate(
            "id => fetch('/api/lettore/suona-brano', {method: 'POST', headers: "
            "{'Content-Type': 'application/json'}, body: JSON.stringify({id})})",
            brano["id"],
        )
        titolo = brano["titolo"]
        suona = aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.titolo === {titolo!r}")
        if not suona:
            return ("sezioni", False, f"{titolo} non arriva a «suona»")
        # un'anacrusi lunga (pre_s) ritarda l'arrivo nella sezione di tutta la sua durata
        anacrusi = [s["inizio_s"] - s["pre_s"] for s in suona["sezioni"]]
        sezioni.first.wait_for(timeout=ATTESA_S * 1000)
        if sezioni.count() > 1:
            # clic semplice: il cambio aspetta la fine della sezione (o del suo giro di loop) e
            # intanto la barra conta battute e battiti che mancano
            corrente = suona["sezione"] or 0
            altra = 1 if corrente != 1 else 0
            sezioni.nth(altra).click()
            armato = aspetta_stato(pagina, f"s.in_attesa?.sezione === {altra}")
            conto = pagina.locator(".stato-attesa .battiti-attesa i").count()
            if not armato or (suona["griglia"] and conto == 0):
                pagina.screenshot(path=cartella / "sezioni.png")
                return ("sezioni", False, f"{titolo}: clic semplice senza attesa o senza conto")
        for i in [*range(1, sezioni.count()), 0]:
            # Maiusc+clic: al prossimo giro di battute, come Maiusc+→
            sezioni.nth(i).click(modifiers=["Shift"])
            attesa = ATTESA_S + anacrusi[i]
            if not aspetta_stato(pagina, f"s.sezione === {i} && !s.in_attesa", attesa):
                stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
                pagina.screenshot(path=cartella / "sezioni.png")
                return (
                    "sezioni",
                    False,
                    f"{titolo}: sezione {i} non raggiunta; {riassunto(stato)}",
                )
    pagina.get_by_role("button", name="Pausa").click()
    return (
        "sezioni",
        True,
        f"{len(adaptive)} brani: clic con attesa e conto, Maiusc+clic su ogni sezione e ritorno",
    )


def prova_frecce(pagina: Page, cartella: Path, adaptive: list[dict]) -> Esito:
    """Per ogni brano con almeno due sezioni, da quella in cui parte: Maiuscolo+freccia porta
    alla vicina al prossimo giro; la freccia opposta chiede di tornare alla fine del giro di loop,
    cioè alla fine della vicina (m8.4)."""
    pagina.evaluate(
        "fetch('/api/lettore/modalita', {method: 'POST', headers: "
        "{'Content-Type': 'application/json'}, body: '{\"modalita\": \"adaptive\"}'})"
    )
    provati = 0
    for brano in adaptive:
        pagina.evaluate(
            "id => fetch('/api/lettore/suona-brano', {method: 'POST', headers: "
            "{'Content-Type': 'application/json'}, body: JSON.stringify({id})})",
            brano["id"],
        )
        titolo = brano["titolo"]
        suona = aspetta_stato(
            pagina,
            f"s.trasporto === 'suona' && s.brano?.titolo === {titolo!r} && s.sezione !== null",
        )
        if not suona:
            return ("frecce", False, f"{titolo} non arriva a «suona»")
        sezioni, da = suona["sezioni"], suona["sezione"]
        if len(sezioni) < 2:
            continue
        a, avanti, indietro = (
            (da + 1, "Shift+ArrowRight", "ArrowLeft")
            if da + 1 < len(sezioni)
            else (da - 1, "Shift+ArrowLeft", "ArrowRight")
        )
        pagina.evaluate("document.activeElement?.blur()")
        pagina.keyboard.press(avanti)
        attesa = ATTESA_S + sezioni[a]["inizio_s"] - sezioni[a]["pre_s"]
        if not aspetta_stato(pagina, f"s.sezione === {a} && !s.in_attesa", attesa):
            stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
            pagina.screenshot(path=cartella / "frecce.png")
            return ("frecce", False, f"{titolo}: {avanti} non arriva a {a}; {riassunto(stato)}")
        pagina.keyboard.press(indietro)
        fine = sezioni[a]["fine_s"]
        if not aspetta_stato(
            pagina,
            f"s.in_attesa?.sezione === {da}"
            f" && Math.abs((s.in_attesa.al_secondo ?? -1) - {fine}) < 0.01",
        ):
            stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
            pagina.screenshot(path=cartella / "frecce.png")
            return (
                "frecce",
                False,
                f"{titolo}: {indietro} non aspetta {fine} s; {riassunto(stato)}",
            )
        provati += 1
    pagina.get_by_role("button", name="Pausa").click()
    return (
        "frecce",
        provati > 0,
        f"{provati} brani: Maiuscolo+freccia al giro, freccia a fine giro",
    )


def prova_passaggio(pagina: Page, cartella: Path, adaptive: list[dict]) -> Esito:
    """Dall'anteprima nella lista: da ogni brano con scheda a una sezione del successivo.

    Il clic aspetta la fine della sezione che suona, come nel brano: il box scelto diventa ambra
    e la barra conta alla rovescia «<sezione> di <titolo>». Maiusc+Mod+clic sullo stesso box passa
    subito; il box diventa ciano quando il brano nuovo suona in quella sezione. L'ultimo brano
    torna al primo: ognuno fa da A e da B.
    """
    if len(adaptive) < 2:
        return ("passaggio", False, "servono almeno due brani con scheda")
    pagina.get_by_role("button", name="Brani", exact=True).click()
    primo = adaptive[0]
    pagina.get_by_role("button", name=f"Passa a {primo['sezioni'][0]} di {primo['titolo']}").click()
    if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.id === {primo['id']!r}"):
        return ("passaggio", False, f"{primo['titolo']} non arriva a «suona»")
    ambra = 0
    for brano in [*adaptive[1:], primo]:
        indice = min(1, len(brano["sezioni"]) - 1)
        box = pagina.get_by_role(
            "button", name=f"Passa a {brano['sezioni'][indice]} di {brano['titolo']}"
        )
        # il passaggio aspetta la battuta solo se il brano che suona ha la griglia
        # (`_waits_for_bar` del regista); senza griglia parte appena il brano nuovo è caricato,
        # e dalla 0.4 il caricamento dura pochi millisecondi: l'ambra non si fa in tempo a vederla
        prima = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
        aspetta_battuta = bool(prima["adaptive_attivo"] and prima["griglia"])
        box.click()
        attesa = True
        if aspetta_battuta:
            try:
                pagina.wait_for_function(
                    "b => b.classList.contains('in-attesa')",
                    arg=box.element_handle(),
                    timeout=1500,
                )
            except PlaywrightTimeout:
                attesa = False
        conto = True
        if aspetta_battuta and attesa:
            # il conto alla rovescia del passaggio, nella barra, con sezione e brano
            nome = f"{brano['sezioni'][indice]} di {brano['titolo']}"
            try:
                pagina.wait_for_function(
                    "n => document.querySelector('.stato-attesa')?.textContent.includes(n)",
                    arg=nome,
                    timeout=1500,
                )
            except PlaywrightTimeout:
                conto = False
        ambra += aspetta_battuta
        # subito: senza aspettare la fine della sezione, che in loop può durare a lungo
        box.click(modifiers=["Shift", "ControlOrMeta"])
        arrivo = (
            f"s.brano?.id === {brano['id']!r} && s.sezione === {indice} && !s.passaggio"
            " && s.adaptive_attivo"
        )
        stato = aspetta_stato(pagina, arrivo)
        if stato is None or not attesa or not conto:
            stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
            pagina.screenshot(path=cartella / "passaggio.png")
            motivo = (
                "box non in ambra subito dopo il clic"
                if not attesa
                else "nessun conto alla rovescia nella barra"
                if not conto
                else "non arrivato dopo Maiusc+Mod+clic"
            )
            return ("passaggio", False, f"{brano['titolo']}: {motivo}; {riassunto(stato)}")
        try:
            pagina.wait_for_function(
                "b => b.classList.contains('corrente')", arg=box.element_handle(), timeout=2000
            )
        except PlaywrightTimeout:
            pagina.screenshot(path=cartella / "passaggio.png")
            return ("passaggio", False, f"{brano['titolo']}: il box non diventa ciano")
    pagina.screenshot(path=cartella / "passaggio.png")
    pagina.get_by_role("button", name="Pausa").click()
    if ambra == 0:
        return ("passaggio", False, "nessun passaggio da un brano con griglia: ambra mai provata")
    return (
        "passaggio",
        True,
        f"{len(adaptive)} passaggi ({ambra} in attesa, con ambra e conto), subito con"
        " Maiusc+Mod+clic, ciano all'arrivo",
    )


def prova_modalita(pagina: Page, cartella: Path, brano: dict) -> Esito:
    """Il selettore Plain|Adaptive mostra la modalità attiva; un clic sull'altra la attiva."""
    pagina.evaluate(
        "id => fetch('/api/lettore/suona-brano', {method: 'POST', headers: "
        "{'Content-Type': 'application/json'}, body: JSON.stringify({id})})",
        brano["id"],
    )
    if not aspetta_stato(pagina, "s.trasporto === 'suona'"):
        return ("modalità", False, f"{brano['titolo']} non arriva a «suona»")
    selettore = pagina.get_by_role("radiogroup", name="Modalità")
    try:
        for nome in ("Plain", "Adaptive", "Plain"):
            selettore.get_by_role("radio", name=nome).click()
            stato = aspetta_stato(pagina, f"s.modalita === {nome.lower()!r}")
            scelta = selettore.get_by_role("radio", checked=True)
            if not stato or scelta.inner_text() != nome:
                stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
                pagina.screenshot(path=cartella / "modalita.png")
                return ("modalità", False, f"clic su {nome}: {riassunto(stato)}")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "modalita.png")
        return ("modalità", False, exc.message.splitlines()[0])
    pagina.get_by_role("button", name="Pausa").click()
    return ("modalità", True, "Plain e Adaptive: evidenziata quella attiva")


def prova_scheda_corrente(pagina: Page, cartella: Path, brano: dict) -> Esito:
    """Dalla barra del lettore si apre la scheda del brano che suona: doppio clic e menu ⋯."""
    pagina.evaluate(
        "id => fetch('/api/lettore/suona-brano', {method: 'POST', headers: "
        "{'Content-Type': 'application/json'}, body: JSON.stringify({id})})",
        brano["id"],
    )
    if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.id === {brano['id']!r}"):
        return ("scheda dal lettore", False, f"{brano['titolo']} non arriva a «suona»")
    barra = pagina.locator(".player-bar .brano-corrente")
    aperture = {
        "doppio clic": lambda: barra.locator(".copertina").dblclick(),
        "menu": lambda: (
            barra.get_by_role("button", name=f"Altre azioni per {brano['titolo']}").click(),
            pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click(),
        ),
    }
    try:
        for modo, apri in aperture.items():
            apri()
            editor = pagina.locator(".editor")
            editor.locator("canvas").first.wait_for(timeout=ATTESA_S * 1000)
            if brano["titolo"] not in editor.inner_text():
                return ("scheda dal lettore", False, f"{modo}: aperta la scheda di un altro brano")
            pagina.get_by_role("button", name="Chiudi").click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "scheda-corrente.png")
        return ("scheda dal lettore", False, f"{modo}: {exc.message.splitlines()[0]}")
    pagina.get_by_role("button", name="Pausa").click()
    return ("scheda dal lettore", True, f"{brano['titolo']}: doppio clic e menu aprono la scheda")


def prova_vai_da_brano(pagina: Page, cartella: Path, base: str, brano: dict) -> Esito:
    """Dal menu del brano che suona: album, artista e le playlist che lo contengono."""
    nome = f"Prova vai {int(time.time())}"
    richiesta = urllib.request.Request(
        f"{base}/api/playlist",
        data=json.dumps({"nome": nome, "brani": [brano["id"]]}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(richiesta, timeout=5) as r:
        PROVA_PLAYLIST.add(json.load(r)["id"])
    pagina.goto(base)  # la libreria dell'interfaccia rilegge le playlist
    pagina.wait_for_load_state("networkidle")
    pagina.evaluate(
        "id => fetch('/api/lettore/suona-brano', {method: 'POST', headers: "
        "{'Content-Type': 'application/json'}, body: JSON.stringify({id})})",
        brano["id"],
    )
    if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.id === {brano['id']!r}"):
        return ("vai dal brano", False, f"{brano['titolo']} non arriva a «suona»")
    mete = {
        "Vai all'album": brano["album"],
        "Vai all'artista": brano["artista"],
        f"Vai a {nome}": nome,
    }
    menu = pagina.locator(".player-bar").get_by_role(
        "button", name=f"Altre azioni per {brano['titolo']}"
    )
    try:
        for voce, titolo in mete.items():
            menu.click()
            pagina.get_by_role("menuitem", name=voce, exact=True).click()
            pagina.locator("h1", has_text=titolo).wait_for(timeout=ATTESA_S * 1000)
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "vai-da-brano.png")
        return ("vai dal brano", False, f"{voce}: {exc.message.splitlines()[0]}")
    finally:
        togli_playlist_di_prova(base)
    pagina.get_by_role("button", name="Pausa").click()
    return ("vai dal brano", True, "album, artista e playlist dal menu del brano che suona")


def prova_altezza_onda(pagina: Page, cartella: Path, titolo: str) -> Esito:
    """La maniglia sotto la forma d'onda la stringe; riaprendo la scheda l'altezza resta."""

    def apri() -> None:
        riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
        riga.click(button="right")
        pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)

    def altezza() -> float:
        box = pagina.locator(".editor canvas").first.bounding_box()
        assert box is not None
        return box["height"]

    def box_maniglia() -> dict:
        # in fondo alla pagina: alla quota di partenza la maniglia sta sotto la barra del lettore
        pagina.locator(".contenuto").evaluate("e => { e.scrollTop = e.scrollHeight }")
        box = maniglia.bounding_box()
        assert box is not None
        return box

    maniglia = pagina.get_by_role("separator", name="Altezza della forma d'onda")
    pagina.get_by_role("button", name="Brani", exact=True).click()
    try:
        apri()
        prima = altezza()
        box = box_maniglia()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        pagina.mouse.move(x, y)
        pagina.mouse.down()
        pagina.mouse.move(x, y - 40, steps=5)
        pagina.mouse.up()
        dopo = altezza()
        pagina.get_by_role("button", name="Chiudi").click()
        apri()
        riaperta = altezza()
        # sul server, così resta dopo il riavvio dell'app (porta nuova, localStorage nuovo)
        pagina.wait_for_timeout(600)
        salvata = _preferenze(pagina).get("lettore.altezzaOnda")
        # rimessa com'era: la preferenza ora sopravvive alle prove
        box = box_maniglia()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        pagina.mouse.move(x, y)
        pagina.mouse.down()
        pagina.mouse.move(x, y + (prima - riaperta), steps=5)
        pagina.mouse.up()
        rimessa = altezza()
        pagina.get_by_role("button", name="Chiudi").click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "altezza-onda.png")
        return ("altezza onda", False, exc.message.splitlines()[0])
    ok = (
        abs(prima - 40 - dopo) <= 2
        and riaperta == dopo
        and salvata == f"{dopo:.0f}"
        and abs(rimessa - prima) <= 2
    )
    return (
        "altezza onda",
        ok,
        f"{prima:.0f} px, trascinata a {dopo:.0f}, riaperta a {riaperta:.0f}, "
        f"sul server {salvata}, rimessa a {rimessa:.0f}",
    )


def _preferenze(pagina: Page) -> dict:
    return pagina.evaluate("fetch('/api/preferenze').then((r) => r.json())")


def prova_muto(pagina: Page, cartella: Path) -> Esito:
    """Il pulsante del muto è un'icona disegnata (non un'emoji) e alterna il muto."""
    iniziale = pagina.evaluate("fetch('/api/lettore').then(r => r.json()).then(s => s.muto)")
    for atteso in (not iniziale, iniziale):
        nome = "Muto" if atteso else "Togli muto"
        pulsante = pagina.get_by_role("button", name=nome, exact=True)
        try:
            pulsante.click(timeout=ATTESA_S * 1000)
        except PlaywrightTimeout as exc:
            pagina.screenshot(path=cartella / "muto.png")
            return ("muto", False, exc.message.splitlines()[0])
        if not aspetta_stato(pagina, f"s.muto === {str(atteso).lower()}"):
            return ("muto", False, f"lo stato non diventa muto={atteso}")
        nuovo = pagina.locator(".volume button.muto")
        if nuovo.inner_text().strip() or nuovo.locator("svg").count() != 1:
            pagina.screenshot(path=cartella / "muto.png")
            return ("muto", False, f"icona non disegnata: {nuovo.inner_text()!r}")
    return ("muto", True, "icona disegnata, muto attivato e tolto")


def prova_doppio_clic(pagina: Page, cartella: Path, base: str, titolo: str) -> Esito:
    """Doppio clic sulla forma d'onda dell'editor, col brano in pausa: il cursore va dove si è
    cliccato (aggancio compreso) e il brano parte da lì in adaptive e continua ad avanzare."""
    modalita_prima = leggi(f"{base}/api/lettore")["modalita"]  # type: ignore[index]
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        pagina.get_by_role("button", name="Ascolta dal cursore").click()
        if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.titolo === {titolo!r}"):
            return ("doppio clic", False, f"{titolo} non arriva a «suona»")
        pausa_barra(pagina).click()
        aspetta_stato(pagina, "s.trasporto === 'pausa'")
        vista = pagina.locator(".onda-scorri").bounding_box()
        assert vista is not None
        pagina.mouse.dblclick(vista["x"] + vista["width"] * 0.6, vista["y"] + vista["height"] * 0.7)
        stato = aspetta_stato(pagina, "s.trasporto === 'suona' && s.modalita === 'adaptive'")
        if not stato:
            return _fallita(pagina, cartella, base, "doppio clic", f"{titolo}: in pausa non parte")
        # il cursore è dove si è cliccato, già agganciato: il brano parte da lì
        piano = pagina.locator(".onda-piano").bounding_box()
        assert piano is not None
        durata = leggi(f"{base}/api/schede/{stato['brano']['id']}")["durata_s"]  # type: ignore[index]
        cursore_px = pagina.locator(".onda-piano .cursore").evaluate("e => e.style.left")
        cursore_s = float(cursore_px[:-2]) * durata / piano["width"]
        partenza = stato["posizione_s"]
        # la prima lettura arriva poco dopo l'avvio: mai prima del cursore, mai molto dopo
        if not (cursore_s - 0.3 <= partenza <= cursore_s + 2):
            return _fallita(
                pagina,
                cartella,
                base,
                "doppio clic",
                f"{titolo}: cursore a {cursore_s:.1f} s, parte da {partenza:.1f} s",
            )
        if not aspetta_stato(
            pagina, f"s.trasporto === 'suona' && s.posizione_s > {partenza + 0.5}"
        ):
            return _fallita(
                pagina,
                cartella,
                base,
                "doppio clic",
                f"{titolo}: parte da {partenza:.1f} s ma non avanza",
            )
    except PlaywrightTimeout as exc:
        return ("doppio clic", False, f"{titolo}: {exc.message.splitlines()[0]}")
    finally:
        pagina.screenshot(path=cartella / "doppio-clic.png")
        _azione(pagina, "stop")
        _azione(pagina, "modalita", {"modalita": modalita_prima})
        aspetta_stato(pagina, f"s.modalita === {modalita_prima!r}")
    pagina.get_by_role("button", name="Chiudi").click()
    return (
        "doppio clic",
        True,
        f"{titolo}: dal punto cliccato ({cursore_s:.1f} s) il brano parte in adaptive e avanza",
    )


def prova_playlist(pagina: Page, base: str) -> Esito:
    """Crea una playlist dalla barra, la elimina dal suo menu, controlla che sia sparita."""
    pagina.get_by_role("button", name="Nuova playlist").click()
    # la pagina della playlist è aperta quando l'intestazione ha il pulsante «⋯»
    pagina.locator(".intestazione-azioni").get_by_role("button", name="Altre azioni per").wait_for(
        timeout=ATTESA_S * 1000
    )
    nome = pagina.locator("h1").first.inner_text()
    playlist = leggi(f"{base}/api/playlist")
    nuova = next((p for p in playlist if p["nome"] == nome), None)  # type: ignore[union-attr,index]
    if nuova is None:
        return ("playlist", False, f"{nome} non salvata")
    PROVA_PLAYLIST.add(nuova["id"])
    pagina.once("dialog", lambda d: d.accept())
    pagina.locator(".con-menu").filter(has_text=nome).click(button="right")
    pagina.get_by_role("menuitem", name="Elimina").click()
    scadenza = time.monotonic() + ATTESA_S
    while time.monotonic() < scadenza:
        if all(p["id"] != nuova["id"] for p in leggi(f"{base}/api/playlist")):  # type: ignore[union-attr,index]
            PROVA_PLAYLIST.discard(nuova["id"])
            return ("playlist", True, f"{nome} creata ed eliminata")
        time.sleep(0.2)
    return ("playlist", False, f"{nome} non eliminata")


def prova_griglia_playlist(pagina: Page, base: str, brani: list[dict]) -> Esito:
    """La voce «Playlist» della barra apre la griglia: una scheda per playlist, nell'ordine
    del server, con il mosaico; un clic sulla scheda apre la playlist."""
    nome = f"Prova griglia {int(time.time())}"
    richiesta = urllib.request.Request(
        f"{base}/api/playlist",
        data=json.dumps({"nome": nome, "brani": [b["id"] for b in brani[:2]]}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(richiesta, timeout=5) as r:
        creata = json.load(r)["id"]
    PROVA_PLAYLIST.add(creata)
    try:
        pagina.locator("nav.sidebar").get_by_role("button", name="Playlist", exact=True).click()
        scheda = pagina.locator(f'li.scheda-album[data-playlist-id="{creata}"]')
        scheda.wait_for(timeout=ATTESA_S * 1000)
        attese = [p["nome"] for p in leggi(f"{base}/api/playlist")]  # type: ignore[union-attr,index]
        viste = pagina.locator("li.scheda-album[data-playlist-id] .nome").all_inner_texts()
        if viste != attese:
            return ("griglia playlist", False, f"schede {viste}, server {attese}")
        if brani and scheda.locator(".mosaico, img").count() == 0:
            return ("griglia playlist", False, f"{nome}: nessuna copertina sulla scheda")
        scheda.locator("button.apri").click()
        titolo = pagina.locator("h1").first
        titolo.wait_for(timeout=ATTESA_S * 1000)
        if titolo.inner_text() != nome:
            return ("griglia playlist", False, f"il clic apre «{titolo.inner_text()}»")
        return (
            "griglia playlist",
            True,
            f"{len(viste)} schede come sul server, {nome} aperta dalla griglia",
        )
    except PlaywrightTimeout as exc:
        return ("griglia playlist", False, exc.message.splitlines()[0])


def prova_riordina_playlist(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Riordino a mano: fuori da «Modifica» non si sposta niente; dentro, trascinamento e
    «Sposta su» salvano l'ordine, che resta dopo il ricaricamento, mentre la playlist suona."""
    nome = f"Prova riordino {int(time.time())}"
    if len(brani) < 3:
        return ("riordina playlist", True, "saltata: servono almeno 3 brani")
    ids = [b["id"] for b in brani[:3]]
    richiesta = urllib.request.Request(
        f"{base}/api/playlist",
        data=json.dumps({"nome": nome, "brani": ids}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(richiesta, timeout=5) as r:
        creata = json.load(r)["id"]
    PROVA_PLAYLIST.add(creata)

    def salvata() -> list[str]:
        return next(p["brani"] for p in leggi(f"{base}/api/playlist") if p["id"] == creata)  # type: ignore[union-attr,index]

    def aspetta_ordine(atteso: list[str]) -> bool:
        scadenza = time.monotonic() + ATTESA_S
        while time.monotonic() < scadenza:
            if salvata() == atteso:
                return True
            time.sleep(0.2)
        return False

    righe = pagina.locator(".elenco-brani .riga:not(.testa)")
    try:
        pagina.goto(base)  # la libreria dell'interfaccia rilegge le playlist
        pagina.wait_for_load_state("networkidle")
        pagina.evaluate(
            "id => fetch('/api/lettore/suona-coda', {method: 'POST', headers: "
            "{'Content-Type': 'application/json'}, body: JSON.stringify({ids: [id], indice: 0})})",
            ids[0],
        )
        if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.id === {ids[0]!r}"):
            return ("riordina playlist", False, "il brano di prova non arriva a «suona»")
        pagina.locator(".con-menu").filter(has_text=nome).get_by_role("button").first.click()
        pagina.locator("h1", has_text=nome).wait_for(timeout=ATTESA_S * 1000)
        righe.nth(len(ids) - 1).wait_for(timeout=ATTESA_S * 1000)
        # fuori da «Modifica» l'ordine non si sposta: niente maniglia,
        # il trascinamento non salva, il menu non ha «Sposta su»
        if righe.locator(".maniglia").count() != 0:
            pagina.screenshot(path=cartella / "riordina-playlist.png")
            return ("riordina playlist", False, "fuori da «Modifica» c'è la maniglia")
        titolo_prima = righe.first.locator(".titolo-nome").bounding_box()
        ultima_prima = righe.last.bounding_box()
        assert titolo_prima is not None and ultima_prima is not None
        pagina.mouse.move(titolo_prima["x"] + 4, titolo_prima["y"] + titolo_prima["height"] / 2)
        pagina.mouse.down()
        pagina.mouse.move(
            titolo_prima["x"] + 40, ultima_prima["y"] + ultima_prima["height"] * 0.9, steps=12
        )
        pagina.mouse.up()
        pagina.wait_for_timeout(800)
        if salvata() != ids:
            pagina.screenshot(path=cartella / "riordina-playlist.png")
            return (
                "riordina playlist",
                False,
                f"fuori da «Modifica» il trascinamento ha riordinato: {salvata()}",
            )
        righe.nth(2).get_by_role("button", name="Altre azioni per", exact=False).click()
        pagina.get_by_role("menuitem", name="Togli da questa playlist").wait_for(
            timeout=ATTESA_S * 1000
        )
        if pagina.get_by_role("menuitem", name="Sposta su", exact=True).count() != 0:
            pagina.screenshot(path=cartella / "riordina-playlist.png")
            return ("riordina playlist", False, "fuori da «Modifica» il menu ha «Sposta su»")
        pagina.keyboard.press("Escape")
        pagina.get_by_role("button", name="Modifica", exact=True).click()
        pagina.get_by_role("button", name="Fine", exact=True).wait_for(timeout=ATTESA_S * 1000)
        # la maniglia compare al passaggio del mouse
        righe.first.hover()
        maniglia = righe.first.locator(".maniglia")
        if pagina.evaluate("e => getComputedStyle(e).opacity", maniglia.element_handle()) != "1":
            pagina.screenshot(path=cartella / "riordina-playlist.png")
            return ("riordina playlist", False, "la maniglia non compare al passaggio del mouse")
        # trascinamento: la prima riga va in fondo
        da = maniglia.bounding_box()
        ultima = righe.last.bounding_box()
        assert da is not None and ultima is not None
        pagina.mouse.move(da["x"] + da["width"] / 2, da["y"] + da["height"] / 2)
        pagina.mouse.down()
        pagina.mouse.move(da["x"] + 40, ultima["y"] + ultima["height"] * 0.9, steps=12)
        pagina.mouse.up()
        trascinato = [*ids[1:], ids[0]]
        if not aspetta_ordine(trascinato):
            pagina.screenshot(path=cartella / "riordina-playlist.png")
            return ("riordina playlist", False, f"dopo il trascinamento: {salvata()}")
        # «Sposta su» dal menu della terza riga
        righe.nth(2).get_by_role("button", name="Altre azioni per", exact=False).click()
        pagina.get_by_role("menuitem", name="Sposta su", exact=True).click()
        con_menu = [trascinato[0], trascinato[2], trascinato[1]]
        if not aspetta_ordine(con_menu):
            pagina.screenshot(path=cartella / "riordina-playlist.png")
            return ("riordina playlist", False, f"dopo «Sposta su»: {salvata()}")
        # dopo il ricaricamento l'elenco ha l'ordine salvato, e il brano suona ancora
        pagina.reload()
        pagina.wait_for_load_state("networkidle")
        pagina.locator(".con-menu").filter(has_text=nome).get_by_role("button").first.click()
        righe.nth(len(ids) - 1).wait_for(timeout=ATTESA_S * 1000)
        titoli = {b["id"]: b["titolo"] for b in brani}
        visibili = righe.locator(".titolo-nome").all_inner_texts()
        if visibili != [titoli[i] for i in con_menu]:
            pagina.screenshot(path=cartella / "riordina-playlist.png")
            return ("riordina playlist", False, f"dopo il ricaricamento: {visibili}")
        if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.id === {ids[0]!r}"):
            return ("riordina playlist", False, "il brano che suonava si è fermato")
        pausa_barra(pagina).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "riordina-playlist.png")
        return ("riordina playlist", False, exc.message.splitlines()[0])
    finally:
        togli_playlist_di_prova(base)
    return (
        "riordina playlist",
        True,
        "fuori da «Modifica» niente riordino; dentro, trascinamento e «Sposta su» salvano l'ordine",
    )


def prova_ordina_e_trascina(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Elenco dei brani: le intestazioni ordinano (crescente, decrescente, naturale) e un brano
    trascinato su una playlist della barra vi si aggiunge, con l'avviso «Aggiunto a …»."""
    if len(brani) < 3:
        return ("ordina e trascina", True, "saltata: servono almeno 3 brani")
    nome = f"Prova trascina {int(time.time())}"
    richiesta = urllib.request.Request(
        f"{base}/api/playlist",
        data=json.dumps({"nome": nome, "brani": []}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(richiesta, timeout=5) as r:
        creata = json.load(r)["id"]
    PROVA_PLAYLIST.add(creata)

    righe = pagina.locator(".elenco-brani .riga:not(.testa)")

    def titoli_visibili() -> list[str]:
        return righe.locator(".titolo-nome").all_inner_texts()

    def intestazione(colonna: str) -> Locator:
        return pagina.locator(f'.elenco-brani .testa button[data-colonna="{colonna}"]')

    try:
        pagina.goto(base)  # la libreria dell'interfaccia rilegge le playlist
        pagina.wait_for_load_state("networkidle")
        pagina.get_by_role("button", name="Brani", exact=True).click()
        righe.first.wait_for(timeout=ATTESA_S * 1000)
        naturale = titoli_visibili()
        intestazione("titolo").click()
        crescente = titoli_visibili()
        intestazione("titolo").click()
        decrescente = titoli_visibili()
        if decrescente != crescente[::-1] or (len(set(crescente)) > 1 and decrescente == crescente):
            pagina.screenshot(path=cartella / "ordina-e-trascina.png")
            return (
                "ordina e trascina",
                False,
                f"dopo due clic su Titolo: {crescente[:3]} poi {decrescente[:3]}",
            )
        voce = pagina.locator(".elenco-brani .testa [role=columnheader]").filter(
            has=pagina.locator('button[data-colonna="titolo"]')
        )
        if voce.get_attribute("aria-sort") != "descending":
            return (
                "ordina e trascina",
                False,
                "l'intestazione attiva non dichiara aria-sort=descending",
            )
        intestazione("titolo").click()
        if titoli_visibili() != naturale:
            pagina.screenshot(path=cartella / "ordina-e-trascina.png")
            return ("ordina e trascina", False, "il terzo clic non riporta all'ordine naturale")
        # l'ordinamento resta dopo il ricaricamento
        intestazione("durata").click()
        ordinati = titoli_visibili()
        pagina.reload()
        pagina.wait_for_load_state("networkidle")
        pagina.get_by_role("button", name="Brani", exact=True).click()
        righe.first.wait_for(timeout=ATTESA_S * 1000)
        if titoli_visibili() != ordinati:
            pagina.screenshot(path=cartella / "ordina-e-trascina.png")
            return (
                "ordina e trascina",
                False,
                "l'ordinamento per durata non resta dopo il ricaricamento",
            )
        intestazione("durata").click()
        intestazione(
            "durata"
        ).click()  # torna all'ordine naturale: la prova non cambia le preferenze
        # trascina la prima riga sulla playlist di prova nella barra
        preso = titoli_visibili()[0]
        da = righe.first.locator(".titolo-testo").bounding_box()
        a = pagina.locator(".con-menu").filter(has_text=nome).bounding_box()
        assert da is not None and a is not None
        pagina.mouse.move(da["x"] + 20, da["y"] + da["height"] / 2)
        pagina.mouse.down()
        pagina.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2, steps=15)
        evidenziata = (
            pagina.locator(".con-menu[data-bersaglio='si']").filter(has_text=nome).count() == 1
        )
        pagina.mouse.up()
        if not evidenziata:
            pagina.screenshot(path=cartella / "ordina-e-trascina.png")
            return (
                "ordina e trascina",
                False,
                "la playlist della barra non si evidenzia sotto il puntatore",
            )
        pagina.locator(".avviso", has_text=f"Aggiunto a {nome}").wait_for(timeout=ATTESA_S * 1000)
        in_playlist = next(p["brani"] for p in leggi(f"{base}/api/playlist") if p["id"] == creata)  # type: ignore[union-attr,index]
        titolo_aggiunto = [b["titolo"] for b in brani if b["id"] in in_playlist]
        if titolo_aggiunto != [preso]:
            pagina.screenshot(path=cartella / "ordina-e-trascina.png")
            return (
                "ordina e trascina",
                False,
                f"nella playlist c'è {titolo_aggiunto}, non {preso}",
            )
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "ordina-e-trascina.png")
        return ("ordina e trascina", False, exc.message.splitlines()[0])
    finally:
        togli_playlist_di_prova(base)
    return (
        "ordina e trascina",
        True,
        "le intestazioni ordinano e ricordano la scelta, il brano trascinato entra nella playlist",
    )


def _aspetta_preferenza(pagina: Page, chiave: str, valore: str) -> bool:
    """Le preferenze arrivano al server con un po' di ritardo: aspetta che ci sia `valore`."""
    scadenza = time.monotonic() + ATTESA_S
    while time.monotonic() < scadenza:
        if _preferenze(pagina).get(chiave) == valore:
            return True
        time.sleep(0.2)
    return False


def prova_sezioni_elenchi(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Il pulsante «Sezioni» dell'intestazione e Mod+Maiusc+E mostrano e nascondono i riquadri
    sotto i brani adaptive: nascosti restano le tacche in miniatura, le righe sono alte come le
    altre, la prima riga visibile non si sposta, la scelta resta dopo una ricarica. Alla fine
    rimette la scelta che c'era."""
    adaptive = [b for b in brani if b["sezioni"]]
    if not adaptive:
        return ("sezioni negli elenchi", True, "saltata: nessun brano adaptive")
    chiave = "sezioni-elenchi"
    iniziale = _preferenze(pagina).get(chiave, "si")
    righe = pagina.locator(".elenco-brani .riga:not(.testa)")
    pulsante = pagina.locator(".elenco-brani .testa-titolo button.mostra-sezioni")

    def vista() -> dict:
        return pagina.evaluate(
            """(() => {
                const p = document.querySelector('.testa-titolo button.mostra-sezioni')
                const altezze = [...document.querySelectorAll('.elenco-brani .riga:not(.testa)')]
                    .map(r => r.getBoundingClientRect().height)
                return {
                    premuto: p?.getAttribute('aria-pressed'),
                    titolo: p?.title,
                    riquadri: document.querySelectorAll('.riga .anteprima-sezioni').length,
                    mini: [...document.querySelectorAll('.riga .sezioni-mini')]
                        .map(m => [m.getAttribute('aria-label'), m.querySelectorAll('i').length]),
                    scarto: altezze.length ? Math.max(...altezze) - Math.min(...altezze) : 0,
                }
            })()"""
        )

    def aspetta(visibili: bool) -> dict | None:
        scadenza = time.monotonic() + ATTESA_S
        while time.monotonic() < scadenza:
            v = vista()
            if v["premuto"] == str(visibili).lower() and (v["riquadri"] > 0) == visibili:
                return v
            time.sleep(0.1)
        return None

    def apri_brani() -> None:
        pagina.get_by_role("button", name="Brani", exact=True).click()
        righe.first.wait_for(timeout=ATTESA_S * 1000)

    def porta_a(visibili: bool) -> None:
        if vista()["premuto"] != str(visibili).lower():
            pulsante.click()
        if aspetta(visibili) is None:
            raise AssertionError(
                f"le sezioni non diventano {'visibili' if visibili else 'nascoste'}"
            )

    def fallita(dettaglio: str) -> Esito:
        pagina.screenshot(path=cartella / "sezioni-elenchi.png")
        return ("sezioni negli elenchi", False, f"{dettaglio}; stato: {vista()}")

    try:
        apri_brani()
        porta_a(True)
        v = vista()
        if v["mini"] or v["riquadri"] != len(adaptive):
            return fallita(
                f"con le sezioni visibili: tacche in più o {len(adaptive)} riquadri attesi"
            )
        if not v["titolo"].startswith("Nascondi le sezioni (") or "+Maiusc+E)" not in v["titolo"]:
            return fallita("il tooltip del pulsante acceso non dice «Nascondi le sezioni (…)»")
        # clic: nascoste, con la mappa in miniatura e righe alte come le altre
        pulsante.click()
        v = aspetta(False)
        if v is None:
            return fallita("il clic non nasconde i riquadri")
        attese = sorted(f"Adaptive, {len(b['sezioni'])} sezioni" for b in adaptive)
        trovate = sorted(etichetta for etichetta, _ in v["mini"])
        if trovate != attese or any(f"{n} sezioni" not in e for e, n in v["mini"]):
            return fallita(f"le mappe in miniatura sono {trovate}, attese {attese}")
        if v["scarto"] > 2:
            return fallita(f"le righe adaptive non sono alte come le altre ({v['scarto']:.0f} px)")
        if not v["titolo"].startswith("Mostra le sezioni ("):
            return fallita("il tooltip del pulsante spento non dice «Mostra le sezioni (…)»")
        pagina.screenshot(path=cartella / "sezioni-elenchi-nascoste.png")
        # Mod+Maiusc+E: mostra, nasconde, mostra
        for visibili in (True, False, True):
            pagina.keyboard.press("ControlOrMeta+Shift+E")
            if aspetta(visibili) is None:
                return fallita(f"Mod+Maiusc+E non porta le sezioni a visibili={visibili}")
        # la scelta resta dopo una ricarica (e sta sul server)
        pulsante.click()
        if aspetta(False) is None or not _aspetta_preferenza(pagina, chiave, "no"):
            return fallita("la scelta «nascoste» non arriva alle preferenze del server")
        pagina.reload()
        pagina.wait_for_load_state("networkidle")
        apri_brani()
        if aspetta(False) is None or vista()["mini"] == []:
            return fallita("dopo la ricarica le sezioni non sono più nascoste")
        porta_a(True)
        scorrimento = _prova_scorrimento_sezioni(pagina, aspetta)
        if scorrimento:
            return fallita(scorrimento)
    except (PlaywrightTimeout, AssertionError) as exc:
        return fallita(_messaggio(exc))
    finally:
        # ripristina la scelta che c'era (anche se la prova si ferma a metà)
        with contextlib.suppress(PlaywrightTimeout, AssertionError):
            apri_brani()
            porta_a(iniziale != "no")
            _aspetta_preferenza(pagina, chiave, "no" if iniziale == "no" else "si")
    return (
        "sezioni negli elenchi",
        True,
        f"{len(adaptive)} brani adaptive: pulsante e Mod+Maiusc+E mostrano e nascondono, "
        "la scelta resta dopo la ricarica",
    )


def _prova_scorrimento_sezioni(pagina: Page, aspetta: Callable[[bool], dict | None]) -> str | None:
    """A metà pagina, cambiando le sezioni la prima riga visibile resta dov'è (a 1 px).
    Elenco troppo corto per scorrere: niente da controllare. Torna l'errore, o None."""
    scorre = pagina.evaluate(
        """(() => {
            const c = document.querySelector('main.contenuto')
            const massimo = c.scrollHeight - c.clientHeight
            if (massimo < 200) return false
            c.scrollTop = massimo / 2
            return true
        })()"""
    )
    if not scorre:
        return None
    misura = """(() => {
        const c = document.querySelector('main.contenuto')
        const cima = c.getBoundingClientRect().top
        const riga = [...document.querySelectorAll('.elenco-brani .riga:not(.testa)')]
            .find(r => r.getBoundingClientRect().bottom > cima)
        return { titolo: riga?.querySelector('.titolo-nome')?.textContent,
                 distanza: riga ? riga.getBoundingClientRect().top - cima : null }
    })()"""
    # la scorciatoia, non il pulsante: l'intestazione non è fissa, a metà pagina il pulsante
    # è fuori vista e il clic di Playwright riporterebbe prima la pagina in cima
    for visibili in (False, True):
        prima = pagina.evaluate(misura)
        pagina.keyboard.press("ControlOrMeta+Shift+E")
        if aspetta(visibili) is None:
            return f"il clic non porta le sezioni a visibili={visibili}"
        dopo = pagina.evaluate(misura)
        if dopo["titolo"] != prima["titolo"] or abs(dopo["distanza"] - prima["distanza"]) > 1:
            return f"la prima riga visibile si sposta: {prima} diventa {dopo}"
    return None


def prova_sottomenu_playlist(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Menu di un brano: «Aggiungi alla playlist» apre un sottomenu laterale. Si sceglie una
    playlist col mouse; riaperto, la playlist è tra le recenti e spenta («Già presente»);
    da tastiera → apre il sottomenu, Esc lo chiude e il fuoco torna sulla voce."""
    if not brani:
        return ("sottomenu playlist", True, "saltata: nessun brano")
    nome = f"Prova sottomenu {int(time.time())}"
    richiesta = urllib.request.Request(
        f"{base}/api/playlist",
        data=json.dumps({"nome": nome, "brani": []}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(richiesta, timeout=5) as r:
        creata = json.load(r)["id"]
    PROVA_PLAYLIST.add(creata)

    righe = pagina.locator(".elenco-brani .riga:not(.testa)")
    voce = pagina.get_by_role("menuitem", name="Aggiungi alla playlist", exact=True)
    sotto = pagina.get_by_role("menu", name="Aggiungi alla playlist", exact=True)

    def stato() -> str:
        return json.dumps(leggi(f"{base}/api/lettore"))[:300]

    try:
        pagina.goto(base)  # la libreria dell'interfaccia rilegge le playlist
        pagina.wait_for_load_state("networkidle")
        pagina.get_by_role("button", name="Brani", exact=True).click()
        righe.first.wait_for(timeout=ATTESA_S * 1000)
        preso = righe.first.locator(".titolo-nome").inner_text()
        righe.first.click(button="right")
        voce.hover()
        sotto.wait_for(timeout=ATTESA_S * 1000)
        finestra = pagina.viewport_size
        riquadro = sotto.bounding_box()
        assert finestra is not None and riquadro is not None
        if riquadro["x"] < 0 or riquadro["x"] + riquadro["width"] > finestra["width"]:
            pagina.screenshot(path=cartella / "sottomenu-playlist.png")
            return ("sottomenu playlist", False, "il sottomenu esce dalla finestra")
        if sotto.get_by_role("menuitem", name="Crea una nuova playlist").count() != 1:
            pagina.screenshot(path=cartella / "sottomenu-playlist.png")
            return ("sottomenu playlist", False, "manca «Crea una nuova playlist»")
        sotto.get_by_role("menuitem", name=nome).click()
        pagina.locator(".avviso", has_text=f"Aggiunto a {nome}").wait_for(timeout=ATTESA_S * 1000)
        in_playlist = next(p["brani"] for p in leggi(f"{base}/api/playlist") if p["id"] == creata)  # type: ignore[union-attr,index]
        titoli = [b["titolo"] for b in brani if b["id"] in in_playlist]
        if titoli != [preso]:
            pagina.screenshot(path=cartella / "sottomenu-playlist.png")
            return ("sottomenu playlist", False, f"nella playlist c'è {titoli}, non {preso}")
        # riaperto: la playlist è la prima tra le recenti, e ha già il brano
        righe.first.click(button="right")
        voce.click()
        sotto.wait_for(timeout=ATTESA_S * 1000)
        primo = sotto.get_by_role("group", name="Usate di recente").get_by_role("menuitem").first
        if nome not in primo.inner_text() or primo.get_attribute("aria-disabled") != "true":
            pagina.screenshot(path=cartella / "sottomenu-playlist.png")
            return (
                "sottomenu playlist",
                False,
                f"tra le recenti: {primo.inner_text()!r}, "
                f"spenta: {primo.get_attribute('aria-disabled')}",
            )
        # tastiera: → porta il fuoco nel sottomenu, Esc lo chiude e torna sulla voce
        voce.focus()
        pagina.keyboard.press("ArrowRight")
        expect(sotto.get_by_role("menuitem").first).to_be_focused(timeout=ATTESA_S * 1000)
        pagina.keyboard.press("Escape")
        expect(sotto).to_have_count(0, timeout=ATTESA_S * 1000)
        expect(voce).to_be_focused(timeout=ATTESA_S * 1000)
        if pagina.get_by_role("menuitem", name="Metti in coda").count() != 1:
            pagina.screenshot(path=cartella / "sottomenu-playlist.png")
            return ("sottomenu playlist", False, "Esc nel sottomenu ha chiuso anche il menu")
        pagina.keyboard.press("Escape")
    except (PlaywrightTimeout, AssertionError) as exc:
        pagina.screenshot(path=cartella / "sottomenu-playlist.png")
        return ("sottomenu playlist", False, f"{str(exc).splitlines()[0]} (lettore: {stato()})")
    finally:
        togli_playlist_di_prova(base)
    return (
        "sottomenu playlist",
        True,
        "sottomenu laterale: aggiunta col mouse, recenti e «Già presente», → ed Esc da tastiera",
    )


def prova_selezione_brani(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Elenco dei brani: Cmd+clic aggiunge e toglie righe, Maiusc+clic seleziona l'intervallo,
    Esc e il clic fuori svuotano; il sottomenu «Aggiungi alla playlist» di una riga selezionata
    vale per tutte, e trascinarla sulla playlist della barra aggiunge tutte le righe selezionate,
    nell'ordine dell'elenco."""
    if len(brani) < 4:
        return ("selezione brani", True, "saltata: servono almeno 4 brani")
    nome = f"Prova selezione {int(time.time())}"
    richiesta = urllib.request.Request(
        f"{base}/api/playlist",
        data=json.dumps({"nome": nome, "brani": []}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(richiesta, timeout=5) as r:
        creata = json.load(r)["id"]
    PROVA_PLAYLIST.add(creata)

    righe = pagina.locator(".elenco-brani .riga:not(.testa)")

    def selezionate() -> list[int]:
        return [
            i for i in range(righe.count()) if righe.nth(i).get_attribute("aria-selected") == "true"
        ]

    def clic(indice: int, modificatori: list[str] | None = None) -> None:
        righe.nth(indice).locator(".titolo-nome").click(modifiers=modificatori)  # type: ignore[arg-type]

    def sbagliata(dettaglio: str) -> Esito:
        pagina.screenshot(path=cartella / "selezione-brani.png")
        return ("selezione brani", False, dettaglio)

    def in_playlist() -> list[str]:
        ids = next(p["brani"] for p in leggi(f"{base}/api/playlist") if p["id"] == creata)  # type: ignore[union-attr,index]
        return [next(b["titolo"] for b in brani if b["id"] == i) for i in ids]

    try:
        pagina.goto(base)  # la libreria dell'interfaccia rilegge le playlist
        pagina.wait_for_load_state("networkidle")
        pagina.get_by_role("button", name="Brani", exact=True).click()
        righe.nth(3).wait_for(timeout=ATTESA_S * 1000)
        clic(1)
        if selezionate() != [1]:
            return sbagliata(f"un clic ha selezionato le righe {selezionate()}, non la 1")
        clic(3, ["Meta"])
        if selezionate() != [1, 3]:
            return sbagliata(f"Cmd+clic: selezionate {selezionate()}, non [1, 3]")
        clic(1, ["Meta"])
        if selezionate() != [3]:
            return sbagliata(f"Cmd+clic su una riga selezionata: {selezionate()}, non [3]")
        clic(0)
        clic(3, ["Shift"])
        if selezionate() != [0, 1, 2, 3]:
            return sbagliata(f"Maiusc+clic: selezionate {selezionate()}, non [0, 1, 2, 3]")
        # Esc svuota la selezione
        pagina.keyboard.press("Escape")
        if selezionate() != []:
            return sbagliata(f"dopo Esc restano selezionate le righe {selezionate()}")
        # un clic fuori dall'elenco la svuota
        clic(2)
        pagina.locator("h1").first.click()
        if selezionate() != []:
            return sbagliata(f"dopo un clic fuori restano selezionate le righe {selezionate()}")
        # il sottomenu di una riga selezionata vale per tutte: niente voci da brano singolo
        titoli = righe.locator(".titolo-nome").all_inner_texts()
        clic(0)
        clic(2, ["Meta"])
        righe.nth(2).click(button="right")
        voce = pagina.get_by_role("menuitem", name="Aggiungi alla playlist", exact=True)
        sotto = pagina.get_by_role("menu", name="Aggiungi alla playlist", exact=True)
        voce.hover()
        sotto.wait_for(timeout=ATTESA_S * 1000)
        if (
            pagina.get_by_role("menuitem", name="Crea scheda adaptive").count()
            or pagina.get_by_role("menuitem", name="Modifica scheda adaptive").count()
        ):
            return sbagliata("il menu di più brani ha la voce della scheda di un solo brano")
        sotto.get_by_role("menuitem", name=nome).click()
        pagina.locator(".avviso", has_text=f"2 aggiunti a {nome}").wait_for(timeout=ATTESA_S * 1000)
        if in_playlist() != [titoli[0], titoli[2]]:
            return sbagliata(f"nella playlist c'è {in_playlist()}, non {titoli[0]}, {titoli[2]}")
        if selezionate() != [0, 2]:
            return sbagliata(f"il sottomenu ha cambiato la selezione: {selezionate()}")
        # trascinare una riga selezionata sulla playlist della barra le aggiunge tutte, in ordine
        clic(3)
        clic(1, ["Meta"])
        da = righe.nth(3).locator(".titolo-testo").bounding_box()
        a = pagina.locator(".con-menu").filter(has_text=nome).bounding_box()
        assert da is not None and a is not None
        pagina.mouse.move(da["x"] + 20, da["y"] + da["height"] / 2)
        pagina.mouse.down()
        pagina.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2, steps=15)
        pagina.mouse.up()
        attesi = [titoli[0], titoli[2], titoli[1], titoli[3]]
        scadenza = time.monotonic() + ATTESA_S
        while len(in_playlist()) < len(attesi) and time.monotonic() < scadenza:
            time.sleep(0.2)
        if in_playlist() != attesi:
            return sbagliata(f"nella playlist c'è {in_playlist()}, non {attesi}")
        if selezionate() != [1, 3]:
            return sbagliata(f"il trascinamento ha cambiato la selezione: {selezionate()}")
    except (PlaywrightTimeout, AssertionError) as exc:
        return sbagliata(str(exc).splitlines()[0])
    finally:
        togli_playlist_di_prova(base)
    return (
        "selezione brani",
        True,
        "Cmd+clic, Maiusc+clic, Esc e clic fuori; sottomenu e trascinamento agiscono sul gruppo",
    )


def togli_playlist_di_prova(base: str) -> None:
    """Se una prova si è fermata a metà, la playlist creata non resta nei dati dell'utente."""
    for id_ in list(PROVA_PLAYLIST):
        richiesta = urllib.request.Request(f"{base}/api/playlist/{id_}", method="DELETE")
        try:
            urllib.request.urlopen(richiesta, timeout=5).close()
        except OSError as exc:
            logger.warning("playlist di prova %s non eliminata: %s", id_, exc)


def prova_metronomo(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Nell'editor, con la griglia: l'icona accende il clic, il pannellino cambia suono e volume.

    Le scelte dell'utente tornano com'erano alla fine (sono salvate in clic.json).
    """
    con_griglia = [b for b in brani if leggi(f"{base}/api/schede/{b['id']}")["griglia"]]  # type: ignore[index]
    if not con_griglia:
        return ("metronomo", False, "nessuna scheda con griglia")
    titolo = con_griglia[0]["titolo"]
    prima = leggi(f"{base}/api/lettore")["clic"]  # type: ignore[index]
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        clic = pagina.get_by_role("button", name="clic sui battiti", exact=True)
        acceso = not prima["acceso"]
        clic.click()
        if not aspetta_stato(pagina, f"s.clic.acceso === {str(acceso).lower()}"):
            return ("metronomo", False, f"l'icona non porta il clic a acceso={acceso}")
        pagina.get_by_role("button", name="volume e suono del clic").click()
        pannello = pagina.get_by_role("dialog", name="Volume e suono del clic")
        pannello.wait_for(timeout=ATTESA_S * 1000)
        pagina.screenshot(path=cartella / "metronomo.png")
        suono = "hihat" if prima["suono"] != "hihat" else "bip"
        pannello.get_by_role("radio", name="Hi-hat" if suono == "hihat" else "Bip").click()
        if not aspetta_stato(pagina, f"s.clic.suono === '{suono}' && s.clic.acceso"):
            return ("metronomo", False, f"il pannellino non porta il suono a {suono}")
        pannello.get_by_label("volume del clic").fill("0.3")
        if not aspetta_stato(pagina, "Math.abs(s.clic.volume - 0.3) < 0.001"):
            return ("metronomo", False, "il cursore non porta il volume a 0.3")
        pagina.keyboard.press("Escape")
        if pannello.count():
            return ("metronomo", False, "Esc non chiude il pannellino")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "metronomo.png")
        return ("metronomo", False, f"{titolo}: {exc.message.splitlines()[0]}")
    finally:
        pagina.evaluate(
            "c => fetch('/api/lettore/clic', {method: 'POST', headers: {'Content-Type': "
            "'application/json'}, body: JSON.stringify(c)})",
            prima,
        )
    pagina.get_by_role("button", name="Chiudi").click()
    return ("metronomo", True, f"{titolo}: acceso, suono, volume; scelte di prima ripristinate")


def prova_salto_netto(pagina: Page, cartella: Path, titolo: str) -> Esito:
    """«netto» toglie la durata del salto, «dissolvenza» la rimette com'era; la prova non salva."""
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        scelta = pagina.get_by_role("radiogroup", name="Cambio di sezione")
        durata = pagina.get_by_label("salto (ms)")
        scelta.get_by_role("radio", name="dissolvenza").click()
        prima = durata.input_value()
        scelta.get_by_role("radio", name="netto").click()
        pagina.screenshot(path=cartella / "salto-netto.png")
        if durata.count():
            return ("salto netto", False, f"{titolo}: con «netto» la durata resta visibile")
        scelta.get_by_role("radio", name="dissolvenza").click()
        dopo = durata.input_value()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "salto-netto.png")
        return ("salto netto", False, f"{titolo}: {exc.message.splitlines()[0]}")
    if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
        pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()
    if dopo != prima:
        return ("salto netto", False, f"{titolo}: dissolvenza {prima} ms tornata {dopo} ms")
    return ("salto netto", True, f"{titolo}: netto e ritorno alla dissolvenza di {prima} ms")


def prova_avanzate(pagina: Page, cartella: Path, titolo: str) -> Esito:
    """Pannello «avanzate» di una sezione (m8.4): chiuso di default; dissolvenza e giro propri
    mostrano il loro campo, «come il brano» lo toglie. La prova non salva."""
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        if not pagina.get_by_label("giro del brano (battute)").count():
            return ("avanzate", False, f"{titolo}: manca il giro del brano")
        if pagina.locator("tr.avanzate").count():
            return ("avanzate", False, f"{titolo}: un pannello avanzate è aperto all'apertura")
        apri = pagina.get_by_role("button", name=re.compile("^Impostazioni avanzate di ")).first
        nome = (apri.get_attribute("aria-label") or "").removeprefix("Impostazioni avanzate di ")
        apri.click()
        transizione = pagina.get_by_role("radiogroup", name=f"Transizione di {nome}")
        transizione.get_by_role("radio", name="dissolvenza").click()
        ms = pagina.get_by_label(f"Dissolvenza di {nome} (ms)")
        ms.wait_for(timeout=ATTESA_S * 1000)
        giro = pagina.get_by_role("radiogroup", name=f"Giro di {nome}")
        giro.get_by_role("radio", name="ogni N battute").click()
        battute = pagina.get_by_label(f"Giro di {nome} (battute)")
        battute.wait_for(timeout=ATTESA_S * 1000)
        pagina.screenshot(path=cartella / "avanzate.png")
        transizione.get_by_role("radio", name="come il brano").click()
        giro.get_by_role("radio", name="come il brano").click()
        rimasti = ms.count() + battute.count()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "avanzate.png")
        return ("avanzate", False, f"{titolo}: {exc.message.splitlines()[0]}")
    if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
        pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()
    if rimasti:
        return ("avanzate", False, f"{titolo}: «come il brano» lascia {rimasti} campi")
    return ("avanzate", True, f"{titolo}, {nome}: transizione e giro propri, poi come il brano")


def prova_annulla(pagina: Page, cartella: Path, titolo: str) -> Esito:
    """Cmd/Ctrl+Z annulla due «+1 movimento», Shift lo ripete; nel nome di una sezione
    l'annulla vale anche scrivendo e toglie la parola intera; la prova non salva."""
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        prima_uno = pagina.get_by_label("prima battuta (s)")
        prima = prima_uno.input_value()
        sposta = pagina.get_by_role("group", name="Sposta la griglia")
        sposta.get_by_role("button", name="+1 movimento").click()
        uno_avanti = prima_uno.input_value()
        sposta.get_by_role("button", name="+1 movimento").click()
        pagina.keyboard.press("ControlOrMeta+z")
        annullato_uno = prima_uno.input_value()
        pagina.keyboard.press("ControlOrMeta+z")
        annullati = prima_uno.input_value()
        pagina.keyboard.press("ControlOrMeta+Shift+z")
        ripetuto = prima_uno.input_value()
        nome = pagina.get_by_label("Nome della sezione").first
        vecchio = nome.input_value()
        nome.click()
        nome.press("End")
        nome.press_sequentially("PROVA")
        scritto = nome.input_value()
        nome.press("ControlOrMeta+z")
        tornato = nome.input_value()
        pagina.screenshot(path=cartella / "annulla.png")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "annulla.png")
        return ("annulla", False, f"{titolo}: {exc.message.splitlines()[0]}")
    if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
        pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()
    if not (annullato_uno == uno_avanti and annullati == prima and ripetuto == uno_avanti):
        return (
            "annulla",
            False,
            f"{titolo}: primo uno {prima}, +1 {uno_avanti}, annullato {annullato_uno}, "
            f"{annullati}, ripetuto {ripetuto}",
        )
    if scritto != vecchio + "PROVA" or tornato != vecchio:
        return ("annulla", False, f"{titolo}: nome {vecchio!r} → {scritto!r} → annulla {tornato!r}")
    return ("annulla", True, f"{titolo}: annulla e ripeti sulla griglia e sul nome di una sezione")


def prova_salva(pagina: Page, cartella: Path, titolo: str) -> Esito:
    """Una modifica accende «non salvata» senza spostare l'onda; Cmd/Ctrl+S manda la scheda
    al server e il segnale si spegne. Il PUT è intercettato: la scheda vera non cambia."""
    salvate: list[dict] = []

    def finto_salvataggio(route: Route) -> None:
        if route.request.method != "PUT":
            route.continue_()
            return
        corpo = json.loads(route.request.post_data or "{}")
        salvate.append(corpo)
        route.fulfill(status=200, content_type="application/json", body=json.dumps(corpo))

    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    pagina.route("**/api/schede/*", finto_salvataggio)
    try:
        onda = pagina.locator(".editor canvas").first
        onda.wait_for(timeout=ATTESA_S * 1000)
        segnale = pagina.locator(".non-salvata")
        if segnale.count():
            return ("salva", False, f"{titolo}: «non salvata» prima di ogni modifica")
        y_prima = onda.bounding_box()["y"]  # type: ignore[index]
        pagina.get_by_label("loop (ms)").fill("37")
        segnale.wait_for(timeout=ATTESA_S * 1000)
        y_dopo = onda.bounding_box()["y"]  # type: ignore[index]
        pagina.screenshot(path=cartella / "salva-non-salvata.png")
        pagina.keyboard.press("ControlOrMeta+s")
        segnale.wait_for(state="detached", timeout=ATTESA_S * 1000)
        pagina.screenshot(path=cartella / "salva-salvata.png")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "salva.png")
        return ("salva", False, f"{titolo}: {exc.message.splitlines()[0]}; PUT {len(salvate)}")
    finally:
        pagina.unroute("**/api/schede/*")
    pagina.get_by_role("button", name="Chiudi").click()
    if abs(y_dopo - y_prima) > 0.5:
        return ("salva", False, f"{titolo}: «non salvata» sposta l'onda da {y_prima} a {y_dopo}")
    if len(salvate) != 1 or salvate[0]["dissolvenze_ms"]["loop"] != 37:
        return ("salva", False, f"{titolo}: salvataggi inviati {salvate}")
    return ("salva", True, f"{titolo}: segnale fermo sul posto, Cmd/Ctrl+S salva e lo spegne")


def prova_sezioni_onda(pagina: Page, cartella: Path, base: str, brano: dict) -> Esito:
    """Dalla tastiera sull'onda: N crea una sezione al cursore, Invio la rinomina sul posto,
    Canc la elimina, Alt+freccia destra sposta il cursore di una battuta; la prova non salva."""
    titolo = brano["titolo"]
    scheda = leggi(f"{base}/api/schede/{brano['id']}")
    inizi = [s["inizio_s"] for s in scheda["sezioni"]] + [scheda["fine_s"]]  # type: ignore[index]
    t = (inizi[-2] + inizi[-1]) / 2 if len(inizi) < 3 else (inizi[1] + inizi[2]) / 2
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        nomi = pagina.get_by_label("Nome della sezione")
        prima = nomi.count()
        piano = pagina.locator(".onda-piano").bounding_box()
        assert piano is not None
        x = piano["x"] + t * piano["width"] / scheda["durata_s"]  # type: ignore[index]
        pagina.mouse.click(x, piano["y"] + piano["height"] / 3)
        cursore = pagina.locator(".lettura-cursore")
        lettura = cursore.inner_text()
        pagina.keyboard.press("Alt+ArrowRight")
        dopo_freccia = cursore.inner_text()
        pagina.keyboard.press("Alt+ArrowLeft")
        pagina.keyboard.press("n")
        nomi.nth(prima).wait_for(timeout=ATTESA_S * 1000)
        pagina.keyboard.press("Enter")
        campo = pagina.locator(".campo-bandierina")
        campo.wait_for(timeout=ATTESA_S * 1000)
        campo.press_sequentially("PROVA")
        campo.press("Enter")
        nomi_dopo = [nomi.nth(i).input_value() for i in range(nomi.count())]
        pagina.screenshot(path=cartella / "sezioni-onda.png")
        pagina.keyboard.press("Delete")
        rimaste = nomi.count()
        # i tasti del lettore restano vivi nell'editor: M due volte, il muto torna com'era
        muto_prima = leggi(f"{base}/api/lettore")["muto"]  # type: ignore[index]
        pagina.keyboard.press("m")
        pagina.wait_for_timeout(500)
        muto_cambiato = leggi(f"{base}/api/lettore")["muto"]  # type: ignore[index]
        pagina.keyboard.press("m")
        frecce = _frecce_nell_editor(pagina, brano)
    except (PlaywrightTimeout, AssertionError) as exc:
        pagina.screenshot(path=cartella / "sezioni-onda.png")
        return ("sezioni sull'onda", False, f"{titolo}: {exc}")
    if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
        pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()
    if muto_cambiato == muto_prima:
        return ("sezioni sull'onda", False, f"{titolo}: M nell'editor non cambia il muto")
    if dopo_freccia == lettura:
        return (
            "sezioni sull'onda",
            False,
            f"{titolo}: Alt+freccia non sposta il cursore ({lettura})",
        )
    if frecce:
        return ("sezioni sull'onda", False, f"{titolo}: {frecce}")
    if "PROVA" not in nomi_dopo or len(nomi_dopo) != prima + 1 or rimaste != prima:
        return (
            "sezioni sull'onda",
            False,
            f"{titolo}: {prima} sezioni, poi {nomi_dopo}, dopo Canc {rimaste}",
        )
    return ("sezioni sull'onda", True, f"{titolo}: N, Invio, Canc e frecce sull'onda")


def _frecce_nell_editor(pagina: Page, brano: dict) -> str | None:
    """Con l'editor aperto e il brano che suona in adaptive, Maiuscolo+freccia cambia sezione
    come nel lettore. Rimette la modalità di prima: le prove dopo la danno per scontata.
    Restituisce il problema, o None."""
    imposta_modalita = (
        "m => fetch('/api/lettore/modalita', {method: 'POST', headers: "
        "{'Content-Type': 'application/json'}, body: JSON.stringify({modalita: m})})"
    )
    prima = pagina.evaluate("fetch('/api/lettore').then(r => r.json()).then(s => s.modalita)")
    pagina.evaluate(imposta_modalita, "adaptive")
    pagina.evaluate(
        "id => fetch('/api/lettore/suona-brano', {method: 'POST', headers: "
        "{'Content-Type': 'application/json'}, body: JSON.stringify({id})})",
        brano["id"],
    )
    suona = aspetta_stato(pagina, "s.trasporto === 'suona' && s.sezione !== null")
    if not suona:
        return "il brano non arriva a «suona» con l'editor aperto"
    da, quante = suona["sezione"], len(suona["sezioni"])
    tasto = "Shift+ArrowRight" if da + 1 < quante else "Shift+ArrowLeft"
    pagina.evaluate("document.activeElement?.blur()")
    pagina.keyboard.press(tasto)
    cambia = aspetta_stato(pagina, f"s.in_attesa != null || s.sezione !== {da}")
    pausa_barra(pagina).click()
    pagina.evaluate(imposta_modalita, prima)
    aspetta_stato(pagina, f"s.modalita === {prima!r}")
    if not cambia:
        return f"{tasto} nell'editor non cambia sezione (da {da})"
    return None


def prova_aiuto(pagina: Page, cartella: Path, titolo: str) -> Esito:
    """La riga di aiuto cambia con ciò che punta il mouse; il registro elenca le modifiche e un
    clic sulla prima torna alla scheda aperta. La prova non salva. «?» e le scorciatoie hanno la
    loro prova (prova_scorciatoie_editor)."""
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    esito: Esito | None = None
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        aiuto = pagina.locator(".riga-aiuto")
        frasi = {}
        for zona, bersaglio in (
            ("segnaposto", pagina.locator(".segnaposto").nth(1)),
            ("lista", pagina.locator(".sezioni-editor tbody tr").first),
            ("griglia", pagina.get_by_label("BPM")),
        ):
            bersaglio.hover()
            frasi[zona] = aiuto.inner_text()
        if len(set(frasi.values())) != 3:
            esito = ("aiuto", False, f"la riga di aiuto non cambia: {frasi}")
        pagina.mouse.move(5, 5)
        prima_uno = pagina.get_by_label("prima battuta (s)")
        prima = prima_uno.input_value()
        sposta = pagina.get_by_role("group", name="Sposta la griglia")
        sposta.get_by_role("button", name="+1 movimento").click()
        sposta.get_by_role("button", name="+1 battuta").click()
        pagina.get_by_role("button", name="Registro delle modifiche").click()
        registro = pagina.get_by_role("dialog", name="Registro delle modifiche")
        voci = registro.get_by_role("button")
        etichette = [voci.nth(i).inner_text() for i in range(voci.count())]
        pagina.screenshot(path=cartella / "aiuto-registro.png")
        voci.first.click()
        tornato = prima_uno.input_value()
        if esito is None and len(etichette) != 3:
            esito = ("aiuto", False, f"registro {etichette}")
        if esito is None and tornato != prima:
            esito = ("aiuto", False, f"dal registro il primo uno torna {tornato}, non {prima}")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "aiuto.png")
        esito = ("aiuto", False, f"{titolo}: {exc.message.splitlines()[0]}")
    pagina.keyboard.press("Escape")
    if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
        pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()
    return esito or ("aiuto", True, f"{titolo}: riga di aiuto e registro")


def prova_evidenziazioni(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Nell'editor la sezione che suona (ciano) e quella scelta (ambra) si vedono insieme e
    seguono il trasporto: suona e pausa sì, fermo e un altro brano no. La prova non salva."""
    brano = brani[0]
    scheda = leggi(f"{base}/api/schede/{brano['id']}")
    sezioni = scheda["sezioni"]  # type: ignore[index]
    if len(sezioni) < 2:
        return ("evidenziazioni", False, f"{brano['titolo']}: serve una scheda con due sezioni")
    t = sezioni[1]["inizio_s"] + 1.0

    def azione(nome: str, corpo: dict) -> None:
        pagina.evaluate(
            "([nome, corpo]) => fetch('/api/lettore/' + nome, {method: 'POST', headers: "
            "{'Content-Type': 'application/json'}, body: JSON.stringify(corpo)})",
            [nome, corpo],
        )

    righe_suona = pagina.locator(".sezioni-editor tr.suona")
    # le prove prima possono lasciare un brano in pausa: si parte da fermo
    azione("stop", {})
    aspetta_stato(pagina, "s.trasporto === 'fermo'")
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=brano["titolo"]).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    esito: Esito | None = None
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        if righe_suona.count():
            esito = ("evidenziazioni", False, "una sezione evidenziata prima di suonare")
        azione("suona-brano", {"id": brano["id"]})
        if esito is None and not aspetta_stato(pagina, "s.trasporto === 'suona'"):
            esito = ("evidenziazioni", False, f"{brano['titolo']} non arriva a «suona»")
        azione("posizione", {"secondi": t})
        # prima il lettore deve arrivare alla sezione: la riga di INTRO c'è già da prima del salto
        arrivato = aspetta_stato(pagina, "s.sezione === 1")
        atteso = sezioni[1]["nome"]
        with contextlib.suppress(PlaywrightTimeout):
            pagina.wait_for_function(
                "n => document.querySelector("
                "'.sezioni-editor tr.suona [aria-label=\"Nome della sezione\"]')?.value === n",
                arg=atteso,
                timeout=ATTESA_S * 1000,
            )
        nome = righe_suona.get_by_label("Nome della sezione").input_value()
        if esito is None and nome != atteso:
            stato = arrivato or leggi(f"{base}/api/lettore")
            esito = (
                "evidenziazioni",
                False,
                f"a {t:.1f} s suona {nome}, non {atteso}; {riassunto(stato)}",
            )
        pagina.locator(".sezioni-editor tbody tr").first.click(position={"x": 5, "y": 5})
        scelta = pagina.locator(".sezioni-editor tr.scelta")
        if esito is None and (scelta.count() != 1 or righe_suona.count() != 1):
            esito = ("evidenziazioni", False, "scelta e sezione che suona non si vedono insieme")
        if esito is None and not pagina.locator(".segnaposto.suona").count():
            esito = ("evidenziazioni", False, "sull'onda la sezione che suona non si vede")
        pagina.screenshot(path=cartella / "evidenziazioni.png")
        azione("pausa", {})
        aspetta_stato(pagina, "s.trasporto === 'pausa'")
        pagina.wait_for_timeout(500)
        if esito is None and righe_suona.count() != 1:
            esito = ("evidenziazioni", False, "in pausa sparisce la sezione che suona")
        azione("stop", {})
        aspetta_stato(pagina, "s.trasporto === 'fermo'")
        righe_suona.first.wait_for(state="detached", timeout=ATTESA_S * 1000)
        if len(brani) > 1:
            azione("suona-brano", {"id": brani[1]["id"]})
            aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano.id === '{brani[1]['id']}'")
            pagina.wait_for_timeout(500)
            if esito is None and righe_suona.count():
                esito = (
                    "evidenziazioni",
                    False,
                    "evidenziata una sezione mentre suona un altro brano",
                )
            azione("stop", {})
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "evidenziazioni.png")
        esito = ("evidenziazioni", False, f"{brano['titolo']}: {exc.message.splitlines()[0]}")
        azione("stop", {})  # un brano rimasto a suonare farebbe scorrere l'onda nelle prove dopo
    if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
        pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()
    return esito or ("evidenziazioni", True, f"{brano['titolo']}: suona, pausa, fermo, altro brano")


def prova_sposta_griglia(pagina: Page, cartella: Path, brano: dict) -> Esito:
    """«+1 movimento» due volte sposta il primo uno di due battiti (brano in levare), «−1»
    lo riporta; trascinare la striscia delle battute sposta la griglia; la prova non salva."""
    titolo = brano["titolo"]
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        prima_uno = pagina.get_by_label("prima battuta (s)")
        bpm = float(pagina.get_by_label("BPM").input_value())
        battiti = int(pagina.get_by_label("battiti per battuta").input_value())
        battito, battuta = 60 / bpm, 60 / bpm * battiti
        prima = float(prima_uno.input_value())
        sposta = pagina.get_by_role("group", name="Sposta la griglia")
        for _ in range(2):
            sposta.get_by_role("button", name="+1 movimento").click()
        avanti = float(prima_uno.input_value())
        atteso = (prima + 2 * battito) % battuta
        if abs((avanti - atteso + battuta / 2) % battuta - battuta / 2) > 0.001:
            return ("sposta griglia", False, f"{titolo}: +2 movimenti da {prima} danno {avanti}")
        for _ in range(2):
            sposta.get_by_role("button", name="−1 movimento").click()
        tornata = float(prima_uno.input_value())
        # senza scorrere la pagina: la riga di aiuto, sempre alta due righe, sta sopra il basso
        # della striscia a questa altezza, e il mouse deve attraversarla
        striscia = pagina.get_by_role(
            "slider", name="Griglia delle battute: trascina per spostarla"
        )
        box = striscia.bounding_box()
        assert box is not None
        # a metà di una battuta: vicino a una linea si prenderebbe quella battuta sola
        pixel = box["width"] / brano["durata_s"]
        x, y = box["x"] + (prima + 10.5 * battuta) * pixel, box["y"] + box["height"] / 2
        pagina.mouse.move(x, y)
        pagina.mouse.down()
        pagina.mouse.move(x + 30, y, steps=5)
        pagina.mouse.up()
        trascinata = float(prima_uno.input_value())
        pagina.screenshot(path=cartella / "sposta-griglia.png")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "sposta-griglia.png")
        return ("sposta griglia", False, f"{titolo}: {exc.message.splitlines()[0]}")
    if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
        pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()
    if abs(tornata - prima) > 0.001 or abs(trascinata - prima) < 0.01:
        return (
            "sposta griglia",
            False,
            f"{titolo}: tornata a {tornata} da {prima}, trascinata a {trascinata}",
        )
    return (
        "sposta griglia",
        True,
        f"{titolo}: uno {prima} → {avanti} (+2 movimenti), ritorno, trascinata {trascinata}",
    )


def prova_sposta_battuta(pagina: Page, cartella: Path, base: str, brano: dict) -> Esito:
    """Con Alt la battuta 5 si sposta da sola (marcatori sulla 4, 5 e 6); trascinare la 10 sposta
    anche le successive (marcatori sulla 9 e 10); il primo uno resta fermo; doppio clic sul rombo
    della 10 lo toglie. La prova non salva."""
    titolo = brano["titolo"]
    scheda = leggi(f"{base}/api/schede/{brano['id']}")
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    rombi = pagina.locator(".ancora")
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        alza_striscia(pagina)
        prima_uno = pagina.get_by_label("prima battuta (s)")
        prima = float(prima_uno.input_value())
        battuta = 60 / float(pagina.get_by_label("BPM").input_value())
        battito = battuta
        battuta *= int(pagina.get_by_label("battiti per battuta").input_value())
        striscia = pagina.get_by_role(
            "slider", name="Griglia delle battute: trascina per spostarla"
        )

        def dove() -> tuple[float, float, float]:
            # rilette ogni volta: dopo la prima modifica la barra «Modifiche non salvate»
            # sposta la forma d'onda più in basso
            box = striscia.bounding_box()
            assert box is not None
            pixel = box["width"] / scheda["durata_s"]  # type: ignore[index]
            return box["x"], box["y"] + box["height"] / 2, pixel

        def trascina_battuta(n: int, dx: float, alt: bool) -> None:
            x0, y, pixel = dove()
            x = x0 + (prima + n * battuta) * pixel
            pagina.mouse.move(x, y)
            if alt:
                pagina.keyboard.down("Alt")
            pagina.mouse.down()
            pagina.mouse.move(x + dx, y, steps=4)
            pagina.mouse.up()
            if alt:
                pagina.keyboard.up("Alt")

        all_inizio = rombi.count()
        # un battito e un quinto: sotto SOGLIA_TRASCINAMENTO_PX (3) è un clic fermo, e uno
        # spostamento sotto mezzo battito torna all'aggancio di prima
        passo = max(4.0, 1.2 * battito * dove()[2])
        trascina_battuta(5, passo, alt=True)
        dopo_sola = rombi.count() - all_inizio
        trascina_battuta(10, passo, alt=False)
        dopo_cascata = rombi.count() - all_inizio
        pagina.screenshot(path=cartella / "sposta-battuta.png")
        rb = pagina.locator(
            ".ancora[aria-label='Marcatore di tempo alla battuta 10']"
        ).bounding_box()
        assert rb is not None
        pagina.mouse.dblclick(rb["x"] + rb["width"] / 2, dove()[1])
        dopo_doppio = rombi.count() - all_inizio
        uno = float(prima_uno.input_value())
    except (PlaywrightTimeout, AssertionError) as exc:
        pagina.screenshot(path=cartella / "sposta-battuta.png")
        messaggio = exc.message.splitlines()[0] if isinstance(exc, PlaywrightTimeout) else repr(exc)
        return ("sposta battuta", False, f"{titolo}: {messaggio}")
    finally:
        if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
            pagina.get_by_role("button", name="Annulla modifiche").click()
        pagina.get_by_role("button", name="Chiudi").click()
    ok = (dopo_sola, dopo_cascata, dopo_doppio) == (3, 5, 4)
    ok = ok and abs(uno - prima) < 0.001
    return (
        "sposta battuta",
        ok,
        f"{titolo}: marcatori in più {dopo_sola} con Alt, {dopo_cascata} a cascata, "
        f"{dopo_doppio} dopo "
        f"il doppio clic; primo uno fermo a {uno}",
    )


def prova_marcatori(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Su ogni brano con griglia: un rombo per marcatore; + Marcatore ne mette uno sulla battuta
    del cursore (0:00, quindi la 1) e il pannello lo mostra; clic sul rombo del primo lo
    sceglie; ×2 raddoppia il BPM; Annulla modifiche torna ai marcatori di prima. Non salva."""
    righe = []
    ok = True
    for brano in brani:
        scheda = leggi(f"{base}/api/schede/{brano['id']}")
        griglia = scheda["griglia"]  # type: ignore[index]
        if not griglia:
            continue
        titolo = brano["titolo"]
        riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(
            has=pagina.get_by_text(titolo, exact=True)
        )
        pagina.get_by_role("button", name="Brani", exact=True).click()
        riga.first.click(button="right")
        pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
        rombi = pagina.locator(".ancora")
        pannello = pagina.locator(".etichetta-marcatore")
        try:
            pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
            prima = rombi.count()
            pagina.get_by_role("button", name="+ Marcatore").click()
            nuovo = (rombi.count() - prima, pannello.inner_text())
            striscia = pagina.get_by_role(
                "slider", name="Griglia delle battute: trascina per spostarla"
            )
            box = striscia.bounding_box()
            assert box is not None
            pixel = box["width"] / scheda["durata_s"]  # type: ignore[index]
            primo_uno = griglia["prima_battuta_s"]
            pagina.mouse.click(box["x"] + primo_uno * pixel, box["y"] + box["height"] / 2)
            scelto = pannello.inner_text()
            bpm = float(pagina.get_by_label("BPM").input_value())
            pagina.get_by_role("button", name="×2").click()
            doppio = float(pagina.get_by_label("BPM").input_value())
            pagina.screenshot(path=cartella / "marcatori.png")
            pagina.get_by_role("button", name="Annulla modifiche").click()
            dopo = rombi.count()
        except (PlaywrightTimeout, AssertionError) as exc:
            pagina.screenshot(path=cartella / "marcatori.png")
            messaggio = (
                exc.message.splitlines()[0] if isinstance(exc, PlaywrightTimeout) else repr(exc)
            )
            return ("marcatori", False, f"{titolo}: {messaggio}")
        finally:
            if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
                pagina.get_by_role("button", name="Annulla modifiche").click()
            pagina.get_by_role("button", name="Chiudi").click()
        attesi = len(griglia["marcatori"])  # type: ignore[index]
        bene = (
            prima == attesi
            and nuovo == (1, "Dalla battuta 1")
            and scelto == "Dalla battuta 0"
            and abs(doppio - 2 * bpm) < 0.01
            and dopo == prima
        )
        ok = ok and bene
        righe.append(
            f"{titolo} {'ok' if bene else 'NO'} "
            f"({prima} rombi, {nuovo}, {scelto}, {bpm} → {doppio})"
        )
    return ("marcatori", ok and bool(righe), "; ".join(righe) or "nessun brano con griglia")


def _rombi_x(pagina: Page) -> list[float]:
    """Dove sono i rombi sul piano dell'onda, a qualunque scorrimento."""
    return pagina.evaluate(
        "(() => { const x0 = document.querySelector('.onda-piano').getBoundingClientRect().x;"
        " return [...document.querySelectorAll('.ancora')]"
        ".map(e => Math.round(e.getBoundingClientRect().x - x0)) })()"
    )


def prova_tratto(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Su ogni brano con griglia: Analizza segna i sospetti e «.» porta il cursore avanti;
    trascinare sul vuoto dell'onda sceglie un tratto di 15 s dal 30 % del brano; «Analizza
    questo tratto» lascia dove sono i rombi prima del tratto (aggiunge al più quelli del raccordo).
    Non salva."""
    righe = []
    ok = True
    for brano in brani:
        scheda = leggi(f"{base}/api/schede/{brano['id']}")
        if not scheda["griglia"]:  # type: ignore[index]
            continue
        titolo = brano["titolo"]
        durata = scheda["durata_s"]  # type: ignore[index]
        riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(
            has=pagina.get_by_text(titolo, exact=True)
        )
        pagina.get_by_role("button", name="Brani", exact=True).click()
        riga.first.click(button="right")
        pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
        cursore = pagina.get_by_label("Cursore", exact=True)
        piano = pagina.locator(".onda-piano")
        try:
            pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
            pagina.get_by_role("button", name="Analizza").first.click()
            pagina.locator("button.in-analisi").wait_for(state="detached", timeout=120_000)
            sospetti = pagina.locator(".sospetto").count()
            piano.click(position={"x": 5, "y": 150})
            da_zero = cursore.inner_text()
            # il primo sospetto può cadere a 0:00: il secondo «.» lo lascia
            for _ in range(min(sospetti, 2)):
                pagina.keyboard.press(".")
            al_sospetto = cursore.inner_text()
            # il tratto: scorre l'onda fin lì, poi trascina sul vuoto
            da, a = 0.3 * durata, 0.3 * durata + 15
            box = piano.bounding_box()
            assert box is not None
            pixel = box["width"] / durata
            pagina.locator(".onda-scorri").evaluate(f"e => e.scrollLeft = {da * pixel - 40}")
            box = piano.bounding_box()
            assert box is not None
            y = box["y"] + 150
            pagina.mouse.move(box["x"] + da * pixel, y)
            pagina.mouse.down()
            pagina.mouse.move(box["x"] + a * pixel, y, steps=6)
            pagina.mouse.up()
            azioni = pagina.locator(".tratto-azioni").inner_text().splitlines()[0]
            inizio_x = da * pixel
            prima = [x for x in _rombi_x(pagina) if x < inizio_x - 2]
            pagina.get_by_role("button", name="Analizza questo tratto").click()
            pagina.locator(".lavoro").wait_for(state="detached", timeout=120_000)
            dopo = [x for x in _rombi_x(pagina) if x < inizio_x - 2]
            errore = pagina.get_by_text("non riuscita").count()
            pagina.screenshot(path=cartella / "tratto.png")
        except (PlaywrightTimeout, AssertionError) as exc:
            pagina.screenshot(path=cartella / "tratto.png")
            messaggio = (
                exc.message.splitlines()[0] if isinstance(exc, PlaywrightTimeout) else repr(exc)
            )
            return ("tratto", False, f"{titolo}: {messaggio}")
        finally:
            if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
                pagina.get_by_role("button", name="Annulla modifiche").click()
            pagina.get_by_role("button", name="Chiudi").click()
        bene = (
            (sospetti == 0 or al_sospetto != da_zero)
            and azioni.startswith("Tratto")
            and dopo[: len(prima)] == prima
            and errore == 0
        )
        ok = ok and bene
        righe.append(
            f"{titolo} {'ok' if bene else 'NO'} ({sospetti} sospetti, «.» "
            f"{da_zero.splitlines()[0]} → {al_sospetto.splitlines()[0]}, {azioni}, "
            f"rombi prima del tratto {prima} → {dopo})"
        )
    return ("tratto", ok and bool(righe), "; ".join(righe) or "nessun brano con griglia")


def prova_dissolvenza_al_volo(pagina: Page, cartella: Path) -> Esito:
    """Dalla barra del lettore: «Netto» vale al posto delle schede, «Come le schede» lo toglie."""
    pulsante = pagina.get_by_role("button", name="cambi netti o sfumati")
    try:
        for nome, atteso in (("Netto", "netto"), ("Come le schede", "brano")):
            pulsante.click(timeout=ATTESA_S * 1000)
            menu = pagina.get_by_role("menu", name="Cambi netti o sfumati")
            if atteso == "netto":
                pagina.screenshot(path=cartella / "dissolvenza-al-volo.png")
            menu.get_by_role("menuitemradio", name=nome).click()
            if not aspetta_stato(pagina, f"s.dissolvenza === '{atteso}'"):
                return ("dissolvenza al volo", False, f"«{nome}» non porta lo stato a {atteso}")
            forzata = "forzata" in (pulsante.get_attribute("class") or "")
            if forzata != (atteso != "brano"):
                return ("dissolvenza al volo", False, f"con {atteso} il pulsante non lo mostra")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "dissolvenza-al-volo.png")
        return ("dissolvenza al volo", False, exc.message.splitlines()[0])
    return ("dissolvenza al volo", True, "netto acceso e rimesso come le schede")


def prova_ripetizione(pagina: Page, cartella: Path, brani: list[dict]) -> Esito:
    """Il pulsante della barra gira spenta → coda → brano → spenta, con l'icona del brano solo
    all'ultimo giro; l'effetto si vede nello stato del lettore: a fine brano ripartono lo stesso
    brano (brano) o il primo della coda (coda), «Avanti» sull'ultimo torna al primo (coda) e sul
    primo va al secondo senza spegnere la ripetizione (brano)."""
    nome = "ripetizione"
    pulsante = pagina.locator(".player-bar button.ripeti")
    lunghi = sorted((b for b in brani if b["durata_s"] > 8), key=lambda b: b["durata_s"])
    if len(lunghi) < 2:
        return (nome, False, "servono due brani più lunghi di 8 s")
    primo, ultimo = lunghi[0], lunghi[1]
    coda = {"ids": [primo["id"], ultimo["id"]]}
    _azione(pagina, "modalita", {"modalita": "plain"})
    _azione(pagina, "ripeti", {"modo": "off"})
    if not aspetta_stato(pagina, "s.ripeti === 'off'"):
        return (nome, False, "la ripetizione non si spegne")
    try:
        for atteso in ("queue", "track", "off"):
            pulsante.click(timeout=ATTESA_S * 1000)
            if not aspetta_stato(pagina, f"s.ripeti === '{atteso}'"):
                return (nome, False, f"il clic non porta la ripetizione a {atteso}")
            premuto = pulsante.get_attribute("aria-pressed")
            uno = pulsante.locator("svg [data-uno]").count()
            if premuto != str(atteso != "off").lower() or uno != int(atteso == "track"):
                pagina.screenshot(path=cartella / "ripetizione.png")
                return (nome, False, f"con {atteso} il pulsante mostra premuto={premuto} uno={uno}")
            if pulsante.locator("svg").count() != 1 or pulsante.inner_text().strip():
                return (nome, False, "icona non disegnata")
            if atteso == "track":
                pagina.screenshot(path=cartella / "ripetizione.png")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "ripetizione.png")
        return (nome, False, exc.message.splitlines()[0])

    def parti(indice: int, modo: str) -> dict | None:
        _azione(pagina, "ripeti", {"modo": modo})
        _azione(pagina, "suona-coda", {**coda, "indice": indice})
        return aspetta_stato(pagina, f"s.trasporto === 'suona' && s.indice_coda === {indice}")

    def verso_la_fine(brano: dict) -> None:
        _azione(pagina, "posizione", {"secondi": brano["durata_s"] - 1.5})

    # ripeti brano: l'ultimo finisce e riparte, senza uscire dalla coda
    if not parti(1, "track"):
        return (nome, False, "la coda non parte dal secondo brano")
    verso_la_fine(ultimo)
    meta = ultimo["durata_s"] / 2
    ripartito = aspetta_stato(
        pagina,
        f"s.trasporto === 'suona' && s.indice_coda === 1 && s.posizione_s < {meta}",
        ATTESA_S + 5,
    )
    if not ripartito:
        stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
        pagina.screenshot(path=cartella / "ripetizione.png")
        return (nome, False, f"il brano non riparte a fine brano; {riassunto(stato)}")
    # ripeti brano: «Avanti» dal primo passa comunque al secondo e la ripetizione resta
    if not parti(0, "track"):
        return (nome, False, "la coda non parte dal primo brano")
    pagina.get_by_role("button", name="Brano successivo").click()
    if not aspetta_stato(pagina, "s.indice_coda === 1 && s.ripeti === 'track'"):
        stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
        return (nome, False, f"«Avanti» con ripeti brano non passa al secondo; {riassunto(stato)}")
    # ripeti coda: l'ultimo finisce e la coda riparte dal primo
    if not parti(1, "queue"):
        return (nome, False, "la coda non parte dal secondo brano")
    verso_la_fine(ultimo)
    giro = aspetta_stato(
        pagina,
        f"s.indice_coda === 0 && s.brano?.id === {primo['id']!r} && s.trasporto !== 'fermo'",
        ATTESA_S + 5,
    )
    if not giro:
        stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
        pagina.screenshot(path=cartella / "ripetizione.png")
        return (nome, False, f"la coda non riparte dal primo; {riassunto(stato)}")
    # ripeti coda: «Avanti» sull'ultimo torna al primo
    if not parti(1, "queue"):
        return (nome, False, "la coda non parte dal secondo brano")
    pagina.get_by_role("button", name="Brano successivo").click()
    if not aspetta_stato(pagina, "s.indice_coda === 0 && s.ripeti === 'queue'", ATTESA_S + 5):
        stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
        return (nome, False, f"«Avanti» sull'ultimo non torna al primo; {riassunto(stato)}")
    _azione(pagina, "ripeti", {"modo": "off"})
    _azione(pagina, "stop")
    return (nome, True, "giro dei tre stati, ripartenza a fine brano e a fine coda, «Avanti»")


def prova_casuale_e_coda(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Il pulsante casuale mescola la coda e tiene primo il brano che suona, spento torna all'ordine
    di prima; nella vista Coda il brano che suona, i prossimi e i già suonati stanno in gruppi
    distinti, i prossimi si trascinano e si tolgono, «Riproduci dopo» mette un brano subito dopo."""
    nome = "casuale e coda"
    if len(brani) < 5:
        return (nome, True, "saltata: servono almeno 5 brani")
    ids = [b["id"] for b in brani[:4]]
    extra = brani[4]["id"]
    pulsante = pagina.locator(".player-bar button.casuale")
    ordine = "s.coda.map(v => v.id).join()"
    try:
        _azione(pagina, "modalita", {"modalita": "plain"})
        _azione(pagina, "ripeti", {"modo": "off"})
        _azione(pagina, "casuale", {"attivo": False})
        _azione(pagina, "suona-coda", {"ids": ids, "indice": 1})
        if not aspetta_stato(pagina, "s.trasporto === 'suona' && s.indice_coda === 1"):
            return _fallita(pagina, cartella, base, nome, "la coda non parte dal secondo brano")
        pulsante.click(timeout=ATTESA_S * 1000)
        mescolata = aspetta_stato(
            pagina, f"s.casuale && s.indice_coda === 0 && s.coda[0].id === {ids[1]!r}"
        )
        if not mescolata or sorted(v["id"] for v in mescolata["coda"]) != sorted(ids):
            return _fallita(
                pagina, cartella, base, nome, "acceso, la coda non apre con il brano che suona"
            )
        if pulsante.get_attribute("aria-pressed") != "true":
            return (nome, False, "acceso, il pulsante non è premuto")
        pulsante.click(timeout=ATTESA_S * 1000)
        originale = ",".join(ids)
        if not aspetta_stato(
            pagina, f"!s.casuale && s.indice_coda === 1 && {ordine} === {originale!r}"
        ):
            return _fallita(
                pagina, cartella, base, nome, "spento, la coda non torna all'ordine di prima"
            )
        # la vista Coda: tre gruppi, e i prossimi sono due (terzo e quarto brano)
        pagina.get_by_role("button", name="Coda", exact=False).first.click()
        for titolo in ("In riproduzione", "Prossimi", "Già suonati"):
            pagina.get_by_role("heading", name=titolo, exact=True).wait_for(timeout=ATTESA_S * 1000)
        righe = pagina.locator(".coda-prossimi .riga")
        if righe.count() != 2:
            return _fallita(pagina, cartella, base, nome, f"i prossimi sono {righe.count()}, non 2")
        # trascinamento: il primo dei prossimi va sotto l'ultimo
        righe.first.hover()
        maniglia = righe.first.locator(".maniglia").bounding_box()
        ultima = righe.last.bounding_box()
        assert maniglia is not None and ultima is not None
        pagina.mouse.move(
            maniglia["x"] + maniglia["width"] / 2, maniglia["y"] + maniglia["height"] / 2
        )
        pagina.mouse.down()
        pagina.mouse.move(maniglia["x"] + 40, ultima["y"] + ultima["height"] * 0.9, steps=12)
        pagina.mouse.up()
        spostata = ",".join([ids[0], ids[1], ids[3], ids[2]])
        if not aspetta_stato(pagina, f"{ordine} === {spostata!r} && s.indice_coda === 1"):
            return _fallita(pagina, cartella, base, nome, "il trascinamento non cambia i prossimi")
        # «Togli dalla coda» dal menu del primo dei prossimi
        righe.first.get_by_role("button", name="Altre azioni per", exact=False).click()
        pagina.get_by_role("menuitem", name="Togli dalla coda", exact=True).click()
        tolta = ",".join([ids[0], ids[1], ids[2]])
        if not aspetta_stato(pagina, f"{ordine} === {tolta!r}"):
            return _fallita(pagina, cartella, base, nome, "«Togli dalla coda» non toglie la voce")
        # «Riproduci dopo»: subito dopo il brano che suona, che non si ferma
        _azione(pagina, "riproduci-dopo", {"id": extra})
        if not aspetta_stato(
            pagina, f"s.trasporto === 'suona' && s.coda[s.indice_coda + 1]?.id === {extra!r}"
        ):
            return _fallita(
                pagina, cartella, base, nome, "«Riproduci dopo» non lo mette dopo quello in corso"
            )
        pagina.screenshot(path=cartella / "coda.png")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "coda.png")
        return (nome, False, exc.message.splitlines()[0])
    finally:
        _azione(pagina, "casuale", {"attivo": False})
        _azione(pagina, "stop")
        # i controlli dopo cercano i brani nell'elenco Brani, non nella vista Coda
        pagina.get_by_role("button", name="Brani", exact=True).click()
    return (
        nome,
        True,
        "casuale acceso e spento, gruppi della coda, trascinamento, «Togli» e «Riproduci dopo»",
    )


def _soundboard(pagina: Page) -> dict:
    """La chiave `soundboard` dello stato del server: lì si vede cosa suona davvero nel motore."""
    return pagina.evaluate("fetch('/api/lettore').then((r) => r.json()).then((s) => s.soundboard)")


def _aspetta_soundboard(pagina: Page, condizione: Callable[[dict], bool], secondi: float) -> dict:
    fine = time.monotonic() + secondi
    stato = _soundboard(pagina)
    while not condizione(stato) and time.monotonic() < fine:
        time.sleep(0.2)
        stato = _soundboard(pagina)
    return stato


def _scheda_soundboard(contenitore: Page | Locator, nome: str) -> Locator:
    """La card di una soundboard nell'elenco, dal nome esatto (il «⋯» lo ripete nell'etichetta)."""
    return contenitore.locator(f".card-sb:has(.nome:text-is({json.dumps(nome)}))").first


def _apri_soundboard(pagina: Page, nome: str | None = None) -> None:
    """Dalla voce Soundboard apre una soundboard dall'elenco a schede: quella chiamata `nome`, o la
    prima dell'elenco."""
    pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True).click(
        timeout=ATTESA_S * 1000
    )
    elenco = pagina.locator(".vista")
    scheda = _scheda_soundboard(elenco, nome) if nome else elenco.locator(".card-sb").first
    scheda.locator(".apri").click(timeout=ATTESA_S * 1000)


def _card_fuori_dalla_finestra(pagina: Page) -> list[int]:
    """Il bordo destro delle card che escono dalla finestra (vuoto = tutte dentro)."""
    return pagina.evaluate(
        "[...document.querySelectorAll('.elenco-sb .card-sb')]"
        ".map((e) => Math.round(e.getBoundingClientRect().right)).filter((r) => r > innerWidth)"
    )


def _prova_azioni_card(pagina: Page, base: str, tavola: dict) -> str | None:
    """Il menu della card, su una copia di prova: duplica, rinomina sul posto con l'avviso del nome
    doppio, elimina e annulla. La soundboard vera non si tocca. Restituisce il problema, o None."""
    nome = tavola["nome"]
    elenco = pagina.locator(".vista")
    copia, ritoccata = f"{nome} copia", f"{nome} prova"

    def da_server(nome_cercato: str) -> dict | None:
        return next((t for t in leggi(f"{base}/api/soundboard") if t["nome"] == nome_cercato), None)  # type: ignore[union-attr]

    def voce(nome_voce: str, su: str) -> None:
        _scheda_soundboard(elenco, su).click(button="right", timeout=ATTESA_S * 1000)
        pagina.get_by_role("menuitem", name=nome_voce, exact=True).click(timeout=ATTESA_S * 1000)

    _scheda_soundboard(elenco, nome).click(button="right", timeout=ATTESA_S * 1000)
    voci = pagina.get_by_role("menuitem").all_inner_texts()
    if voci != ["Apri", "Rinomina", "Duplica", "Elimina"]:
        return f"il menu della card ha le voci {voci}"
    pagina.get_by_role("menuitem", name="Duplica", exact=True).click()
    try:
        _scheda_soundboard(elenco, copia).wait_for(timeout=ATTESA_S * 1000)
        sul_server = da_server(copia)
        if not sul_server or sul_server["suoni"] != tavola["suoni"]:
            return f"la copia sul server non ha gli stessi suoni: {sul_server}"
        # rinomina sul posto: un nome già usato avvisa ma non blocca, Esc lascia tutto com'era
        voce("Rinomina", copia)
        campo = elenco.locator("input.nome-in-modifica")
        campo.fill(nome)
        avviso = pagina.locator(".card-sb .nome-doppio")
        avviso.wait_for(timeout=ATTESA_S * 1000)
        if f"«{nome} 2»" not in avviso.inner_text():
            return f"l'avviso del nome doppio non propone «{nome} 2»: {avviso.inner_text()}"
        campo.press("Escape")
        if da_server(copia) is None:
            return "Esc ha cambiato il nome"
        voce("Rinomina", copia)
        elenco.locator("input.nome-in-modifica").fill(ritoccata)
        elenco.locator("input.nome-in-modifica").press("Enter")
        _scheda_soundboard(elenco, ritoccata).wait_for(timeout=ATTESA_S * 1000)
        if da_server(ritoccata) is None:
            return "il nuovo nome non è arrivato al server"
        # elimina con l'avviso e annulla: la soundboard torna con gli stessi suoni
        voce("Elimina", ritoccata)
        pagina.locator(".avviso-annulla").wait_for(timeout=ATTESA_S * 1000)
        if da_server(ritoccata) is not None:
            return "eliminata ma ancora sul server"
        pagina.locator(".avviso-annulla").get_by_role("button", name="Annulla").click()
        _scheda_soundboard(elenco, ritoccata).wait_for(timeout=ATTESA_S * 1000)
        rimessa = da_server(ritoccata)
        if not rimessa or rimessa["suoni"] != tavola["suoni"]:
            return f"l'Annulla non ha rimesso la soundboard coi suoi suoni: {rimessa}"
        return None
    finally:
        # la copia di prova sparisce comunque, con il nome che ha in quel momento
        for presente in (copia, ritoccata):
            if da_server(presente):
                with contextlib.suppress(PlaywrightTimeout):
                    voce("Elimina", presente)
        pagina.wait_for_timeout(500)


def prova_soundboard_tutte(pagina: Page, cartella: Path, base: str) -> Esito:
    """Tutte le soundboard a schede dalla voce Soundboard: ognuna c'è con la sua miniatura, nessuna
    esce dalla finestra (anche stretta), aperta la voce resta evidenziata, un'ambientazione nuova
    crea la sua sezione (poi torna com'era), il menu della card duplica, rinomina ed elimina."""
    tavole = leggi(f"{base}/api/soundboard")
    if not tavole:
        return ("tutte le soundboard", True, "nessuna soundboard da mostrare")
    tavola = tavole[0]  # type: ignore[index]
    nome, prima = tavola["nome"], tavola["ambientazione"]
    griglia = pagina.locator(".vista")
    voce = pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True)
    campo = pagina.get_by_label("Ambientazione")

    def ambientazione(valore: str) -> None:
        pagina.get_by_role("button", name="Modifica", exact=True).click()
        campo.fill(valore)
        campo.press("Enter")  # il campo salva quando si esce
        pagina.get_by_role("button", name="Suona", exact=True).click()

    try:
        pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True).click(
            timeout=ATTESA_S * 1000
        )
        for t in tavole:  # type: ignore[union-attr]
            _scheda_soundboard(griglia, t["nome"]).wait_for(timeout=ATTESA_S * 1000)
        if pagina.locator(".card-sb .miniatura-sb").count() != len(tavole):  # type: ignore[arg-type]
            return ("tutte le soundboard", False, "non ogni card ha la sua miniatura")
        finestra = pagina.viewport_size
        altezza = finestra["height"] if finestra else 800
        for larghezza in (900, 1280):
            pagina.set_viewport_size({"width": larghezza, "height": altezza})
            fuori = _card_fuori_dalla_finestra(pagina)
            if fuori:
                pagina.screenshot(path=cartella / "soundboard-tutte.png")
                return (
                    "tutte le soundboard",
                    False,
                    f"con la finestra a {larghezza} px escono dal bordo: {fuori}",
                )
        if finestra:
            pagina.set_viewport_size(finestra)
        problema = _prova_azioni_card(pagina, base, tavola)  # type: ignore[arg-type]
        pagina.screenshot(path=cartella / "soundboard-tutte.png")
        if problema:
            return ("tutte le soundboard", False, problema)
        _scheda_soundboard(griglia, nome).locator(".apri").click()
        pagina.get_by_role("heading", name=nome, level=1).wait_for(timeout=ATTESA_S * 1000)
        if voce.get_attribute("aria-current") != "page":
            pagina.screenshot(path=cartella / "soundboard-tutte.png")
            return ("tutte le soundboard", False, f"voce Soundboard non evidenziata dentro {nome}")
        ambientazione("Prova app")
        pagina.get_by_role("button", name="Prova app").click(timeout=ATTESA_S * 1000)
        regione = pagina.get_by_role("region", name="Prova app")
        _scheda_soundboard(regione, nome).wait_for(timeout=ATTESA_S * 1000)
        pagina.screenshot(path=cartella / "soundboard-tutte-ambientazione.png")
        _scheda_soundboard(regione, nome).locator(".apri").click()
        ambientazione(prima or "")
        rimessa = next(t for t in leggi(f"{base}/api/soundboard") if t["id"] == tavola["id"])  # type: ignore[union-attr,index]
        if rimessa["ambientazione"] != prima:  # type: ignore[index]
            return ("tutte le soundboard", False, f"ambientazione non rimessa: {rimessa}")
        pagina.get_by_role("button", name="Album", exact=True).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "soundboard-tutte.png")
        return ("tutte le soundboard", False, exc.message.splitlines()[0])
    return (
        "tutte le soundboard",
        True,
        f"{len(tavole)} a schede con miniatura, dentro la finestra; "  # type: ignore[arg-type]
        "menu: duplica, rinomina, elimina e annulla; "
        f"in {nome} la voce resta accesa; sezione per ambientazione",
    )


def prova_cerca_suoni(pagina: Page, cartella: Path, base: str) -> Esito:
    """Il pannello Cerca suoni si apre dalla soundboard a tutta finestra: senza chiavi rimanda alle
    Impostazioni, con le chiavi mostra il campo di ricerca; Esc lo chiude. Non cerca davvero: la
    prova non usa la rete."""
    stato = leggi(f"{base}/api/freesound")
    pannello = pagina.get_by_role("complementary", name="Cerca suoni su Freesound")
    try:
        _apri_soundboard(pagina)
        pagina.get_by_role("button", name="Cerca suoni", exact=True).click(timeout=ATTESA_S * 1000)
        if stato["configurato"]:  # type: ignore[index]
            pannello.get_by_role("searchbox", name="Cosa cerchi").wait_for(timeout=ATTESA_S * 1000)
            atteso = "campo di ricerca"
        else:
            pannello.get_by_role("button", name="Apri Impostazioni").wait_for(
                timeout=ATTESA_S * 1000
            )
            atteso = "senza chiavi rimanda alle Impostazioni"
        # il pannello entra con `cerca-entra` (opacità 0 e scala 0,99): si misura a regime
        pannello.evaluate("el => Promise.all(el.getAnimations().map((a) => a.finished))")
        pagina.screenshot(path=cartella / "cerca-suoni.png")
        # a tutta finestra: il pannello copre il contenuto, non la barra laterale né il lettore
        riquadro = pannello.bounding_box()
        contenuto = pagina.locator(".contenuto").bounding_box()
        if riquadro is None or contenuto is None or riquadro["width"] < contenuto["width"] - 2:
            return ("cerca suoni", False, "il pannello non copre tutto il contenuto")
        # Esc lo chiude; lo stesso pulsante lo riapre
        pagina.keyboard.press("Escape")
        pannello.wait_for(state="detached", timeout=ATTESA_S * 1000)
        pagina.get_by_role("button", name="Cerca suoni", exact=True).click(timeout=ATTESA_S * 1000)
        pannello.get_by_role("button", name="Torna alla soundboard").click()
        pannello.wait_for(state="detached", timeout=ATTESA_S * 1000)
        pagina.get_by_role("button", name="Impostazioni", exact=True).click()
        pagina.get_by_role("heading", name="Freesound").wait_for(timeout=ATTESA_S * 1000)
        pagina.get_by_role("button", name="Album", exact=True).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "cerca-suoni.png")
        return ("cerca suoni", False, exc.message.splitlines()[0])
    return (
        "cerca suoni",
        True,
        f"pannello a tutta finestra ({atteso}); Esc lo chiude; Freesound nelle Impostazioni",
    )


SEZIONI_IMPOSTAZIONI = [
    "Ascolto",
    "Libreria",
    "Soundboard",
    "Temi",
    "Scorciatoie",
    "Avanzate",
    "Diagnostica del motore",
]


def _controlla_diagnostica(pagina: Page, base: str) -> str | None:
    """La sezione «Diagnostica del motore» mostra la riga di comando con cui è partito Pd (senza
    audio nella prova: `-noaudio`) e si può aggiornare e copiare. None se va, altrimenti perché no.
    Non si legge cosa finisce negli appunti: il permesso dipende dalla finestra dell'app."""
    sezione = pagina.get_by_role("region", name="Diagnostica del motore")
    blocco = sezione.locator("pre.diagnostica-testo")
    blocco.wait_for(timeout=ATTESA_S * 1000)
    dati = leggi(f"{base}/api/diagnostica", attesa_s=ATTESA_S)
    riga = dati["riga_di_comando"]  # type: ignore[index]
    testo = blocco.inner_text()
    frequenze = sezione.get_by_label("Frequenze dell'audio").inner_text()
    if f"Chiesta a Pd: {dati['frequenza_hz']} Hz" not in frequenze:  # type: ignore[index]
        return f"diagnostica: la frequenza chiesta non è nel riepilogo ({frequenze!r})"
    hz = dati["frequenza_dispositivo_hz"]  # type: ignore[index]
    if hz is not None and f"{hz} Hz" not in frequenze:
        return (
            f"diagnostica: la frequenza dell'uscita ({hz} Hz) non è nel riepilogo ({frequenze!r})"
        )
    if hz is None and not dati["frequenza_dispositivo_nota"]:  # type: ignore[index]
        return "diagnostica: frequenza dell'uscita non letta e senza motivo"
    if not riga or riga not in testo:
        return f"diagnostica: la riga di comando {riga!r} non è nel blocco"
    if "-noaudio" not in riga:
        return f"diagnostica: la prova gira senza audio, ma Pd è partito con {riga!r}"
    if not sezione.get_by_role("button", name="Copia").is_enabled():
        return "diagnostica: Copia non è attivo con i dati letti"
    sezione.get_by_role("button", name="Aggiorna").click()
    sezione.get_by_role("button", name="Aggiorna").wait_for(timeout=ATTESA_S * 1000)
    blocco.wait_for(timeout=ATTESA_S * 1000)
    return None


def prova_impostazioni(pagina: Page, cartella: Path, base: str) -> Esito:
    """Impostazioni a sezioni: l'indice porta a ognuna, Freesound sta in Soundboard, il motore in
    Avanzate con un tasto della sua misura, il registro è una riga che si apre con un clic."""
    registro = leggi(f"{base}/api/registro")
    try:
        pagina.get_by_role("button", name="Impostazioni", exact=True).click(timeout=ATTESA_S * 1000)
        indice = pagina.get_by_role("navigation", name="Sezioni delle impostazioni")
        voci = indice.get_by_role("link").all_inner_texts()
        if voci != SEZIONI_IMPOSTAZIONI:
            return ("impostazioni", False, f"indice: {voci}")
        indice.get_by_role("link", name="Avanzate").click()
        avanzate = pagina.get_by_role("region", name="Avanzate")
        # la sezione si vede tutta, sotto la barra in alto (l'ultima non può salire di più); se è
        # più alta della finestra (c'è il blocco Audio di Pd) parte appena sotto la barra
        try:
            pagina.wait_for_function(
                "el => { const r = el.getBoundingClientRect(); "
                "const barra = document.querySelector('.barra-alta').getBoundingClientRect(); "
                "return r.top >= barra.bottom && "
                "(r.bottom <= innerHeight || r.top <= barra.bottom + 100) }",
                arg=avanzate.element_handle(),
                timeout=ATTESA_S * 1000,
            )
        except PlaywrightTimeout:
            # la geometria del momento, per capire se la pagina era già in fondo
            misure = pagina.evaluate(
                "el => { const r = el.getBoundingClientRect(); "
                "const barra = document.querySelector('.barra-alta').getBoundingClientRect(); "
                "let s = el.parentElement; "
                "while (s && s.scrollHeight <= s.clientHeight) s = s.parentElement; "
                "s = s || document.scrollingElement; "
                "return `top ${Math.round(r.top)}, bottom ${Math.round(r.bottom)}, "
                "barra ${Math.round(barra.bottom)}, finestra ${innerHeight}, "
                "scroll ${Math.round(s.scrollTop)} di ${s.scrollHeight - s.clientHeight}` }",
                avanzate.element_handle(),
            )
            pagina.screenshot(path=cartella / "impostazioni.png")
            return ("impostazioni", False, f"Avanzate non sotto la barra: {misure}")
        riavvia = avanzate.get_by_role("button", name="Riavvia motore")
        larghezza = riavvia.bounding_box()["width"]  # type: ignore[index]
        if larghezza > 300:
            return ("impostazioni", False, f"Riavvia motore largo {larghezza:.0f} px")
        soundboard = pagina.get_by_role("region", name="Soundboard")
        soundboard.get_by_role("heading", name="Freesound").wait_for(timeout=ATTESA_S * 1000)
        errore = _controlla_diagnostica(pagina, base)
        if errore:
            pagina.screenshot(path=cartella / "impostazioni.png")
            return ("impostazioni", False, errore)
        dettaglio = "registro vuoto"
        if registro:
            apri = pagina.get_by_role("button", name="Mostra il registro")
            if pagina.locator(".registro li").count() != 0:
                return ("impostazioni", False, "registro aperto prima del clic")
            apri.click()
            righe = pagina.locator(".registro li").count()
            if righe != len(registro):  # type: ignore[arg-type]
                return ("impostazioni", False, f"registro: {righe} righe su {len(registro)}")  # type: ignore[arg-type]
            dettaglio = f"registro chiuso, aperto con un clic ({righe} righe)"
            pagina.get_by_role("button", name="Nascondi il registro").click()
        pagina.screenshot(path=cartella / "impostazioni.png")
        pagina.get_by_role("button", name="Album", exact=True).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "impostazioni.png")
        return ("impostazioni", False, exc.message.splitlines()[0])
    return (
        "impostazioni",
        True,
        f"indice a 7 sezioni, Avanzate raggiunta, diagnostica con la riga di Pd; {dettaglio}",
    )


def prova_predefiniti(pagina: Page, cartella: Path, base: str) -> Esito:
    """Un predefinito cambiato nelle Impostazioni arriva al server; poi si rimette com'era."""
    prima = leggi(f"{base}/api/predefiniti")
    try:
        pagina.get_by_role("button", name="Impostazioni", exact=True).click(timeout=ATTESA_S * 1000)
        campo = pagina.get_by_role("spinbutton", name="Dissolvenza tra brani in secondi")
        mostrato = campo.input_value(timeout=ATTESA_S * 1000)
        atteso = f"{prima['dissolvenza_brani_ms'] / 1000:g}"  # type: ignore[index]
        if mostrato != atteso:
            return ("predefiniti", False, f"dissolvenza mostrata {mostrato}, sul server {atteso}")
        nuovo = 2.5 if atteso != "2.5" else 2
        campo.fill(str(nuovo))
        campo.press("Enter")
        scadenza = time.monotonic() + ATTESA_S
        salvato = None
        while time.monotonic() < scadenza:
            salvato = leggi(f"{base}/api/predefiniti")["dissolvenza_brani_ms"]  # type: ignore[index]
            if salvato == nuovo * 1000:
                break
            time.sleep(0.2)
        pagina.get_by_role("region", name="Soundboard").get_by_text("Volume all'avvio").wait_for(
            timeout=ATTESA_S * 1000
        )
        pagina.screenshot(path=cartella / "predefiniti.png")
        pagina.get_by_role("button", name="Album", exact=True).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "predefiniti.png")
        return ("predefiniti", False, exc.message.splitlines()[0])
    finally:
        richiesta = urllib.request.Request(
            f"{base}/api/predefiniti",
            data=json.dumps(prima).encode(),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        urllib.request.urlopen(richiesta, timeout=5).close()
    if salvato != nuovo * 1000:
        return ("predefiniti", False, f"dissolvenza sul server {salvato}, attesa {nuovo * 1000}")
    return ("predefiniti", True, f"dissolvenza {atteso} s → {nuovo:g} s sul server, poi rimessa")


def prova_audio_pd(pagina: Page, cartella: Path, base: str) -> Esito:
    """Impostazioni → Avanzate → Audio di Pd: API e frequenze sono quelle del server; un buffer
    cambiato e applicato arriva a Pd (lo dice la diagnostica) e si salva; poi si rimette com'era."""
    opzioni = leggi(f"{base}/api/audio/opzioni")
    prima = leggi(f"{base}/api/predefiniti")
    nuovo = 120 if prima["buffer_ms"] != 120 else 150  # type: ignore[index]
    attesa_ms = ATTESA_AVVIO_S * 1000
    try:
        pagina.get_by_role("button", name="Impostazioni", exact=True).click(timeout=ATTESA_S * 1000)
        blocco = pagina.get_by_role("region", name="Avanzate").locator(".audio-pd")
        blocco.get_by_role("heading", name="Audio di Pd").wait_for(timeout=ATTESA_S * 1000)
        applica = blocco.get_by_role("button", name="Applica e riavvia il motore")
        expect(applica).to_be_visible(timeout=ATTESA_S * 1000)
        # il titolo e «Applica» ci sono subito; l'elenco delle API arriva con la risposta del server
        # («Leggo le opzioni…» prima): senza questa attesa le option lette sono vuote
        expect(blocco.get_by_label("API audio")).to_be_visible(timeout=ATTESA_S * 1000)
        api = [a["nome"] for a in opzioni["api"]]  # type: ignore[index]
        if blocco.get_by_label("API audio").locator("option").all_inner_texts() != api:
            return ("audio di Pd", False, f"le API della pagina non sono quelle del server ({api})")
        frequenze = [f"{hz} Hz" for hz in opzioni["frequenze_hz"]]  # type: ignore[index]
        # dalla 0.4 frequenza e buffer stanno in «Opzioni avanzate», chiuse finché non si cambiano;
        # la prima voce della frequenza è «Automatica (… Hz)», quella della Qualità scelta
        avanzate = blocco.locator("details.audio-pd-avanzate")
        if avanzate.get_attribute("open") is None:
            avanzate.locator("summary").click()
        mostrate = blocco.get_by_label("Frequenza").locator("option").all_inner_texts()
        if not mostrate or not mostrate[0].startswith("Automatica (") or mostrate[1:] != frequenze:
            return (
                "audio di Pd",
                False,
                f"le frequenze della pagina sono {mostrate}, non Automatica + {frequenze}",
            )
        if applica.is_enabled():
            return ("audio di Pd", False, "Applica è attivo senza nessuna modifica")
        blocco.get_by_label("Buffer", exact=True).select_option("manuale")
        campo = blocco.get_by_role("spinbutton", name="Buffer in millisecondi")
        campo.fill(str(nuovo))
        campo.press("Enter")
        expect(applica).to_be_enabled(timeout=ATTESA_S * 1000)
        applica.click()
        # il motore riparte con il buffer nuovo: la diagnostica, riletta da sola, mostra la sua riga
        diagnostica = pagina.get_by_role("region", name="Diagnostica del motore")
        expect(diagnostica.locator("pre.diagnostica-testo")).to_contain_text(
            f"-audiobuf {nuovo}", timeout=attesa_ms
        )
        expect(applica).to_be_visible(timeout=attesa_ms)
        salvato = leggi(f"{base}/api/predefiniti")["buffer_ms"]  # type: ignore[index]
        if salvato != nuovo:
            return ("audio di Pd", False, f"buffer sul server {salvato}, atteso {nuovo}")
        if leggi(f"{base}/api/diagnostica")["buffer_ms"] != nuovo:  # type: ignore[index]
            return ("audio di Pd", False, f"Pd non è ripartito con un buffer di {nuovo} ms")
        if applica.is_enabled():
            return ("audio di Pd", False, "Applica è ancora attivo dopo aver applicato")
        pagina.screenshot(path=cartella / "audio-pd.png")
        pagina.get_by_role("button", name="Album", exact=True).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "audio-pd.png")
        return ("audio di Pd", False, exc.message.splitlines()[0])
    except AssertionError as exc:
        pagina.screenshot(path=cartella / "audio-pd.png")
        return ("audio di Pd", False, str(exc).splitlines()[0])
    finally:
        # ogni valore com'era: se il buffer è cambiato il motore riparte un'altra volta
        richiesta = urllib.request.Request(
            f"{base}/api/predefiniti",
            data=json.dumps(prima).encode(),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        urllib.request.urlopen(richiesta, timeout=ATTESA_AVVIO_S).close()
    return (
        "audio di Pd",
        True,
        f"API e frequenze dal server; buffer {nuovo} ms applicato, visto in diagnostica, rimesso",
    )


ID_PROVA_FREESOUND = 900001


def prova_scaricamento_freesound(pagina: Page, cartella: Path) -> Esito:
    """Peso del file nella scheda del suono e avanzamento in MB durante lo scaricamento. Freesound
    è simulato nel browser: niente rete, e lo scaricamento finisce con un errore, così nessun
    suono si aggiunge."""
    sospese: list[Route] = []

    def rispondi(dati: object) -> Callable[[Route], None]:
        return lambda route: route.fulfill(json=dati)

    def sospendi(route: Route) -> None:
        sospese.append(route)

    risultato = {
        "id": ID_PROVA_FREESOUND,
        "nome": "Prova pioggia.wav",
        "durata_s": 41.5,
        "autore": "prova",
        "tag": ["rain"],
        "anteprima": "",
        "pagina": "https://freesound.org/",
        "forma_onda": None,
        "peso_b": 2_400_000,
        "licenza": "CC0",
        "tipo_file": "wav",
        "descrizione": None,
        "voto_medio": None,
        "num_voti": None,
        "download": None,
        "creato": None,
        "frequenza_hz": None,
        "canali": None,
        "forma_onda_l": None,
        "spettrogramma_l": None,
    }
    finti = {
        r"/api/freesound$": rispondi({"configurato": True, "collegato": True}),
        r"/api/freesound/cerca\?": rispondi(
            {"totale": 1, "altri": False, "risultati": [risultato]}
        ),
        rf"/api/freesound/suoni/{ID_PROVA_FREESOUND}/scaricamento$": rispondi(
            {"arrivati_b": 1_200_000, "attesi_b": 2_400_000}
        ),
        # lo scaricamento resta in corso finché la prova non lo chiude
        rf"/api/freesound/suoni/{ID_PROVA_FREESOUND}$": sospendi,
    }
    for percorso, gestore in finti.items():
        pagina.route(re.compile(percorso), gestore)
    pannello = pagina.get_by_role("complementary", name="Cerca suoni su Freesound")
    try:
        _apri_soundboard(pagina)
        pagina.get_by_role("button", name="Cerca suoni", exact=True).click(timeout=ATTESA_S * 1000)
        campo = pannello.get_by_role("searchbox", name="Cosa cerchi")
        campo.fill("pioggia")
        campo.press("Enter")
        pannello.get_by_role("option", name="Prova pioggia.wav").wait_for(timeout=ATTESA_S * 1000)
        # la scheda del primo risultato è già aperta: il peso sta nella riga del file
        pannello.get_by_text("WAV, 2,4 MB").wait_for(timeout=ATTESA_S * 1000)
        pannello.get_by_role("button", name=re.compile(r"^Aggiungi in «")).click()
        pannello.get_by_text("1,2 MB di 2,4 MB").wait_for(timeout=ATTESA_S * 1000)
        pannello.get_by_role("button", name="Scarico…").first.wait_for(timeout=ATTESA_S * 1000)
        pagina.screenshot(path=cartella / "scaricamento-freesound.png")
        sospese[0].fulfill(status=400, json={"detail": "prova: scaricamento interrotto"})
        pannello.get_by_text("Non scaricato: prova: scaricamento interrotto").wait_for(
            timeout=ATTESA_S * 1000
        )
        pannello.get_by_role("button", name="Torna alla soundboard").click()
        pagina.get_by_role("button", name="Album", exact=True).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "scaricamento-freesound.png")
        return ("scaricamento freesound", False, exc.message.splitlines()[0])
    finally:
        for percorso, gestore in finti.items():
            pagina.unroute(re.compile(percorso), gestore)
    return (
        "scaricamento freesound",
        True,
        "peso nella scheda, 1,2 MB di 2,4 MB, errore sotto «Aggiungi»",
    )


NOME_PROVA_SOUNDBOARD = "Prova nuova soundboard"


def prova_nuova_soundboard(pagina: Page, cartella: Path, base: str) -> Esito:
    """Nuova soundboard dalla pagina Soundboard: la finestra chiede nome e ambientazione,
    la pagina si apre in Modifica con Cerca suoni e i filtri. Non cerca davvero;
    la soundboard poi si elimina."""
    prima = {t["id"] for t in leggi(f"{base}/api/soundboard")}  # type: ignore[union-attr,index]
    try:
        pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True).click(
            timeout=ATTESA_S * 1000
        )
        pagina.get_by_role("button", name="Nuova soundboard").first.click(timeout=ATTESA_S * 1000)
        finestra = pagina.get_by_role("dialog", name="Nuova soundboard")
        finestra.get_by_role("textbox", name="Nome").fill(NOME_PROVA_SOUNDBOARD)
        finestra.get_by_role("combobox", name="Ambientazione").fill("Prova")
        finestra.get_by_role("button", name="Crea e cerca suoni").click()
        pannello = pagina.get_by_role("complementary", name="Cerca suoni su Freesound")
        pannello.wait_for(timeout=ATTESA_S * 1000)
        if leggi(f"{base}/api/freesound")["configurato"]:  # type: ignore[index]
            pannello.get_by_role("radiogroup", name="Tipo di suono").wait_for(
                timeout=ATTESA_S * 1000
            )
        pagina.locator('.momento button[data-momento="modifica"][aria-pressed="true"]').wait_for(
            timeout=ATTESA_S * 1000
        )
        pagina.screenshot(path=cartella / "nuova-soundboard.png")
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "nuova-soundboard.png")
        return ("nuova soundboard", False, exc.message.splitlines()[0])
    finally:
        nuove = [
            t
            for t in leggi(f"{base}/api/soundboard")  # type: ignore[union-attr]
            if t["id"] not in prima  # type: ignore[index]
        ]
        for t in nuove:
            richiesta = urllib.request.Request(
                f"{base}/api/soundboard/{t['id']}",  # type: ignore[index]
                method="DELETE",
            )
            urllib.request.urlopen(richiesta, timeout=5).close()
    creata = [(t["nome"], t["ambientazione"]) for t in nuove]  # type: ignore[index]
    if creata != [(NOME_PROVA_SOUNDBOARD, "Prova")]:
        return ("nuova soundboard", False, f"creata male: {creata}")
    pagina.get_by_role("button", name="Album", exact=True).click()
    return ("nuova soundboard", True, "nome e ambientazione salvati, Modifica e Cerca suoni aperti")


def prova_soundboard(pagina: Page, cartella: Path) -> Esito:
    """Aprire la soundboard carica i suoni nel motore; un tasto accende un loop, un altro fa un
    colpo che abbassa la musica; la striscia resta da ogni pagina; Esc sfuma."""
    striscia = pagina.locator(".striscia-soundboard")
    try:
        _apri_soundboard(pagina, "Taverna del Drago")
        # 21 file convertiti e caricati a pezzi nel motore: la prima volta ci vuole qualche secondo
        stato = _aspetta_soundboard(
            pagina, lambda s: s["file"] and set(s["file"].values()) <= {"pronto", "errore"}, 60
        )
        mancanti = sorted(f for f, v in stato["file"].items() if v != "pronto")
        if not stato["file"] or mancanti:
            pagina.screenshot(path=cartella / "soundboard.png")
            return ("soundboard", False, f"suoni non caricati nel motore: {mancanti or stato}")
        pagina.keyboard.press("2")
        acceso = "Pioggia sulla finestra, loop, acceso, tasto 2"
        pagina.get_by_role("button", name=acceso).wait_for(timeout=ATTESA_S * 1000)
        # «Abbassa la musica sotto i colpi» è dell'utente: la prova la legge, non la cambia
        ducking = pagina.evaluate(
            "fetch('/api/soundboard/taverna-del-drago')"
            ".then((r) => r.json()).then((t) => t.ducking)"
        )
        pagina.keyboard.press("5")
        stato = _aspetta_soundboard(
            pagina, lambda s: s["colpi"] and (s["musica_abbassata"] or not ducking), 3
        )
        if not stato["colpi"] or (ducking and not stato["musica_abbassata"]):
            pagina.screenshot(path=cartella / "soundboard.png")
            return ("soundboard", False, f"il colpo del tasto 5 non suona: {stato}")
        if not ducking and stato["musica_abbassata"]:
            return ("soundboard", False, f"musica abbassata con il ducking spento: {stato}")
        if "Pioggia sulla finestra" not in striscia.inner_text():
            pagina.screenshot(path=cartella / "soundboard.png")
            return (
                "soundboard",
                False,
                f"la striscia non mostra il loop: {striscia.inner_text()!r}",
            )
        pagina.get_by_role("button", name="Album", exact=True).click()
        if "Pioggia sulla finestra" not in striscia.inner_text(timeout=ATTESA_S * 1000):
            pagina.screenshot(path=cartella / "soundboard.png")
            return ("soundboard", False, "cambiando pagina la striscia sparisce")
        pagina.keyboard.press("Escape")
        pagina.get_by_text("Sfumo tutto…").wait_for(timeout=ATTESA_S * 1000)
        pagina.screenshot(path=cartella / "soundboard.png")
        stato = _aspetta_soundboard(pagina, lambda s: not s["musica_abbassata"], 5)
        if stato["accesi"] or stato["musica_abbassata"]:
            return ("soundboard", False, f"dopo Esc qualcosa suona ancora: {stato}")
        pagina.get_by_role("button", name="Chiudi la soundboard").click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "soundboard.png")
        return ("soundboard", False, exc.message.splitlines()[0])
    return (
        "soundboard",
        True,
        "suoni nel motore, tasto 2 accende la pioggia, tasto 5 suona"
        + (" e abbassa la musica" if ducking else " (ducking spento, musica piena)")
        + ", Esc sfuma",
    )


def prova_griglia_proposta(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Su un brano con scheda senza griglia, accendere «Griglia» la fa proporre all'analisi."""
    senza = [b for b in brani if leggi(f"{base}/api/schede/{b['id']}")["griglia"] is None]  # type: ignore[index]
    if not senza:
        return ("griglia proposta", True, "tutte le schede hanno già una griglia")
    titolo = senza[0]["titolo"]
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        pagina.get_by_label("Griglia", exact=True).check()
        pagina.get_by_text("Proposta dall'analisi").wait_for(timeout=60_000)
        bpm = pagina.get_by_label("BPM").input_value()
    except PlaywrightTimeout as exc:
        return ("griglia proposta", False, f"{titolo}: {exc.message.splitlines()[0]}")
    finally:
        pagina.screenshot(path=cartella / "griglia-proposta.png")
    # la scheda resta com'era: la prova non salva
    pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()
    return ("griglia proposta", True, f"{titolo}: {bpm} BPM dall'analisi")


def _messaggio(exc: Exception) -> str:
    """La causa in una riga: per un `expect` fallito anche il valore trovato."""
    if isinstance(exc, PlaywrightTimeout):
        return exc.message.splitlines()[0]
    righe = [r.strip() for r in str(exc).splitlines() if r.strip()]
    return " ".join(righe[:2]) if righe else repr(exc)


def _fallita(pagina: Page, cartella: Path, base: str, nome: str, dettaglio: str) -> Esito:
    """Una prova nuova che non riesce: screenshot e stato del lettore, per leggere la causa."""
    pagina.screenshot(path=cartella / f"{nome.replace(' ', '-')}.png")
    return (nome, False, f"{dettaglio}; {riassunto(leggi(f'{base}/api/lettore'))}")  # type: ignore[arg-type]


def _json(base: str, percorso: str, metodo: str = "GET", corpo: object = None) -> object:
    richiesta = urllib.request.Request(
        f"{base}{percorso}",
        data=None if corpo is None else json.dumps(corpo).encode(),
        headers={"Content-Type": "application/json"},
        method=metodo,
    )
    with urllib.request.urlopen(richiesta, timeout=10) as risposta:
        return json.load(risposta)


def _azione(pagina: Page, nome: str, corpo: dict | None = None) -> None:
    pagina.evaluate(
        "([nome, corpo]) => fetch('/api/lettore/' + nome, {method: 'POST', headers: "
        "{'Content-Type': 'application/json'}, body: JSON.stringify(corpo)})",
        [nome, corpo or {}],
    )


def _apri_scheda(pagina: Page, titolo: str) -> None:
    pagina.get_by_role("button", name="Brani", exact=True).click()
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(
        has=pagina.get_by_text(titolo, exact=True)
    )
    riga.first.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)


def _chiudi_scheda(pagina: Page) -> None:
    """Chiude l'editor senza salvare: prima si annullano le modifiche, o chiederebbe conferma."""
    if not pagina.locator(".editor").count():
        return
    if pagina.get_by_role("heading", name="Impostazioni", level=1).count():
        pagina.get_by_label("Indietro").click()  # l'editor era nascosto dalle scorciatoie
    if pagina.get_by_role("button", name="Annulla modifiche").is_enabled():
        pagina.get_by_role("button", name="Annulla modifiche").click()
    pagina.get_by_role("button", name="Chiudi").click()


def _scorri_su(pagina: Page) -> None:
    pagina.locator(".contenuto").evaluate("e => { e.scrollTop = 0 }")


def _punto_libero(pagina: Page, x: float, y: float) -> float:
    """Sposta `x` di lato finché sotto non c'è un segnaposto, una maniglia o un rombo."""
    for _ in range(8):
        occupato = pagina.evaluate(
            "([x, y]) => !!document.elementFromPoint(x, y)?.closest("
            "'.segnaposto, .maniglia-pre, .sospetto, .ancora, .striscia-battute')",
            [x, y],
        )
        if not occupato:
            return x
        x += 14
    return x


def prova_marcatori_selezione(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Come in Reaper, su ogni brano con griglia: un clic fermo su una linea di battuta non crea
    marcatori; il clic sul rombo di uno nuovo lo seleziona e Canc lo toglie; Maiuscolo+clic
    sull'onda sceglie un tratto e i campi numerici ne mostrano inizio e fine; «Azzera griglia»
    lascia un solo marcatore e Cmd/Ctrl+Z lo riporta. La prova non salva."""
    nome = "marcatori selezione"
    righe = []
    for brano in brani:
        scheda = leggi(f"{base}/api/schede/{brano['id']}")
        griglia = scheda["griglia"]  # type: ignore[index]
        if not griglia:
            continue
        titolo = brano["titolo"]
        durata = scheda["durata_s"]  # type: ignore[index]
        primo = griglia["marcatori"][0]
        battuta = 60 / primo["bpm"] * primo["battiti"]
        # la linea provata sta prima del secondo marcatore: lì il tempo è quello del primo
        seguenti = [m["battuta"] for m in griglia["marcatori"] if m["battuta"] > 0]
        k = min(3, (min(seguenti) if seguenti else 8) - 1)
        if k < 1:
            return (nome, False, f"{titolo}: il secondo marcatore sta sulla battuta 1")
        tolleranza = max(60 / m["bpm"] * m["battiti"] for m in griglia["marcatori"]) / 2 + 0.02
        _apri_scheda(pagina, titolo)
        rombi = pagina.locator(".ancora")
        uno = pagina.get_by_label("prima battuta (s)")
        try:
            prima, uno_prima = rombi.count(), uno.input_value()
            etichette_prima = {r.get_attribute("aria-label") for r in rombi.all()}
            # 1. clic fermo su una linea senza marcatore
            alza_striscia(pagina)
            striscia = pagina.get_by_role(
                "slider", name="Griglia delle battute: trascina per spostarla"
            )
            box = striscia.bounding_box()
            assert box is not None
            x = box["x"] + (griglia["prima_battuta_s"] + k * battuta) * box["width"] / durata
            pagina.mouse.click(x, box["y"] + box["height"] / 2)
            fermo = rombi.count() - prima
            _scorri_su(pagina)
            # 2. un marcatore nuovo, il clic sul suo rombo lo seleziona, Canc lo toglie
            pagina.get_by_role("button", name="+ Marcatore").click()
            expect(rombi).to_have_count(prima + 1)
            nuova = next(
                r.get_attribute("aria-label")
                for r in rombi.all()
                if r.get_attribute("aria-label") not in etichette_prima
            )
            rombo = pagina.locator(f".ancora[aria-label='{nuova}']")
            alza_striscia(pagina)
            r = rombo.bounding_box()
            assert r is not None
            pagina.mouse.click(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
            expect(rombo).to_have_class(re.compile(r"\bselezionato\b"))
            expect(rombo).to_have_attribute("aria-pressed", "true")
            pagina.screenshot(path=cartella / "marcatori-selezione.png")
            pagina.keyboard.press("Delete")
            expect(rombi).to_have_count(prima)
            # 3. un tratto con Maiuscolo+clic: i campi mostrano inizio e fine
            _scorri_su(pagina)
            piano = pagina.locator(".onda-piano")
            vista = pagina.locator(".onda-scorri").bounding_box()
            pb = piano.bounding_box()
            assert vista is not None and pb is not None
            pixel = pb["width"] / durata
            y = pb["y"] + 150
            x1 = _punto_libero(pagina, pb["x"] + 0.3 * vista["width"], y)
            x2 = _punto_libero(pagina, pb["x"] + 0.6 * vista["width"], y)
            pagina.mouse.click(x1, y)
            pagina.keyboard.down("Shift")
            pagina.mouse.click(x2, y)
            pagina.keyboard.up("Shift")
            da = float(pagina.get_by_label("inizio del tratto (s)").input_value())
            a = float(pagina.get_by_label("fine del tratto (s)").input_value())
            t1, t2 = (x1 - pb["x"]) / pixel, (x2 - pb["x"]) / pixel
            # 4. Azzera griglia lascia un solo marcatore, Cmd/Ctrl+Z li riporta
            pagina.get_by_role("button", name="+ Marcatore").click()
            n_marcatori = rombi.count()
            pagina.get_by_role("button", name="Azzera griglia").click()
            expect(rombi).to_have_count(1)
            azzerato = uno.input_value()
            pagina.keyboard.press("ControlOrMeta+z")
            expect(rombi).to_have_count(n_marcatori)
            ripreso = uno.input_value()
        except (PlaywrightTimeout, AssertionError, StopIteration) as exc:
            return _fallita(pagina, cartella, base, nome, f"{titolo}: {_messaggio(exc)}")
        finally:
            _chiudi_scheda(pagina)
        problemi = []
        if fermo != 0:
            problemi.append(f"il clic fermo sulla battuta {k} crea {fermo} marcatori")
        if not (a > da and abs(da - t1) <= tolleranza and abs(a - t2) <= tolleranza):
            problemi.append(f"tratto {da}–{a} s per i clic a {t1:.2f} e {t2:.2f} s")
        if n_marcatori < 2 or float(azzerato) != 0 or ripreso != uno_prima:
            problemi.append(
                f"azzera: uno {uno_prima} → {azzerato} → {ripreso}, {n_marcatori} rombi"
            )
        righe.append(
            f"{titolo} {'NO ' + '; '.join(problemi) if problemi else 'ok'} "
            f"(battuta {k} ferma, rombo {nuova} scelto e tolto, tratto {da}–{a} s, "
            f"azzera {n_marcatori} → 1 → {n_marcatori})"
        )
        if problemi:
            return (nome, False, "; ".join(righe))
    return (nome, bool(righe), "; ".join(righe) or "nessun brano con griglia")


def _nomi_standard(quante: int) -> list[str]:
    """INTRO, A, B, …, Z, AA, AB, …: come lettere di colonna, senza lo zero."""

    def lettere(n: int) -> str:
        nome = ""
        k = n + 1
        while k > 0:
            nome = chr(65 + (k - 1) % 26) + nome
            k = (k - 1) // 26
        return nome

    return ["INTRO", *(lettere(i - 1) for i in range(1, quante))]


def prova_nomi_standard(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Su ogni brano con scheda, «Nomi standard» rinomina le sezioni INTRO, A, B… e si spegne;
    Cmd/Ctrl+Z riporta i nomi di prima. La prova non salva."""
    nome = "nomi standard"
    for brano in brani:
        titolo = brano["titolo"]
        _apri_scheda(pagina, titolo)
        nomi = pagina.get_by_label("Nome della sezione")
        pulsante = pagina.get_by_role("button", name="Nomi standard")
        try:
            atteso = _nomi_standard(nomi.count())
            if [n.input_value() for n in nomi.all()] == atteso:
                # già standard (pulsante spento): se ne cambia uno, così c'è da rinominare
                nomi.last.fill("PROVA")
            prima = [n.input_value() for n in nomi.all()]
            pulsante.click()
            dopo = [n.input_value() for n in nomi.all()]
            pagina.screenshot(path=cartella / "nomi-standard-dopo.png")
            spento = pulsante.is_disabled()
            pagina.keyboard.press("ControlOrMeta+z")
            tornati = [n.input_value() for n in nomi.all()]
        except PlaywrightTimeout as exc:
            return _fallita(pagina, cartella, base, nome, f"{titolo}: {_messaggio(exc)}")
        finally:
            _chiudi_scheda(pagina)
        if dopo != atteso or not spento or tornati != prima:
            return _fallita(
                pagina,
                cartella,
                base,
                nome,
                f"{titolo}: {prima} → {dopo} (attesi {atteso}, pulsante spento {spento}) → "
                f"annulla {tornati}",
            )
    return (nome, True, f"{len(brani)} brani: INTRO, A, B… e Cmd/Ctrl+Z riporta i nomi")


def _sezioni_fuori_posto(
    prima: list[dict], dopo: list[dict], primo_uno_s: float | None
) -> list[str]:
    """Le sezioni che l'analisi ha cambiato di nome o spostato di oltre 100 ms. Un'intro che
    cominciava prima del primo «uno» e senza pre-sezione parte dal primo «uno» (l'audio prima
    suona come sua pre-sezione): non è un errore."""
    if [s["nome"] for s in prima] != [s["nome"] for s in dopo]:
        return [f"nomi {[s['nome'] for s in prima]} → {[s['nome'] for s in dopo]}"]
    fuori = []
    for i, (p, d) in enumerate(zip(prima, dopo, strict=True)):
        sale_al_primo_uno = (
            i == 0
            and p.get("pre_s") is None
            and primo_uno_s is not None
            and p["inizio_s"] < primo_uno_s
        )
        if sale_al_primo_uno and d["inizio_s"] >= p["inizio_s"]:
            continue
        if abs(d["inizio_s"] - p["inizio_s"]) > 0.1:
            fuori.append(f"{p['nome']} {p['inizio_s']:.3f} → {d['inizio_s']:.3f} s")
    return fuori


def prova_analizza_brano(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Su ogni brano con scheda e più sezioni, «Analizza» (tutto il brano) tiene le sezioni
    dell'utente: stessi nomi nella tabella, inizi entro 100 ms da quelli di prima, e la griglia
    c'è. Si guarda la risposta dell'analisi (cosa decide il server) e i nomi nell'editor (cosa
    ne fa l'interfaccia). La prova non salva."""
    nome = "analizza il brano"
    righe = []
    for brano in brani:
        titolo = brano["titolo"]
        scheda = leggi(f"{base}/api/schede/{brano['id']}")
        sezioni = scheda["sezioni"]  # type: ignore[index]
        if len(sezioni) < 2:
            continue
        _apri_scheda(pagina, titolo)
        try:
            with pagina.expect_response(
                lambda r: r.url.endswith("/analizza"), timeout=ATTESA_S * 1000
            ) as risposta:
                pagina.get_by_role("button", name="Analizza").first.click()
            if not risposta.value.ok:
                _chiudi_scheda(pagina)
                return _fallita(
                    pagina, cartella, base, nome, f"{titolo}: risposta {risposta.value.status}"
                )
            analisi = risposta.value.json()
            pagina.locator("button.in-analisi").wait_for(state="detached", timeout=120_000)
            nomi = [n.input_value() for n in pagina.get_by_label("Nome della sezione").all()]
            pagina.screenshot(path=cartella / "analizza-brano.png")
        except PlaywrightTimeout as exc:
            _chiudi_scheda(pagina)
            return _fallita(pagina, cartella, base, nome, f"{titolo}: {_messaggio(exc)}")
        _chiudi_scheda(pagina)
        nuova = analisi["scheda"]
        primo_uno = (scheda["griglia"] or {}).get("prima_battuta_s")  # type: ignore[index]
        fuori = _sezioni_fuori_posto(sezioni, nuova["sezioni"], primo_uno)
        if not nuova["griglia"] or fuori or nomi != [s["nome"] for s in sezioni]:
            return _fallita(
                pagina,
                cartella,
                base,
                nome,
                f"{titolo}: griglia {'sì' if nuova['griglia'] else 'NO'}, sezioni cambiate "
                f"{fuori or 'no'}, nomi nell'editor {nomi} (attesi {[s['nome'] for s in sezioni]})",
            )
        righe.append(f"{titolo} {len(sezioni)} sezioni, {len(analisi['sospetti'])} sospetti")
    return (
        nome,
        bool(righe),
        "; ".join(righe) + " (sezioni al loro posto, griglia presente)"
        if righe
        else "nessun brano con più sezioni",
    )


def prova_clic_uscendo(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Il metronomo acceso nell'editor si spegne uscendo (stato `clic` del lettore); le scelte
    dell'utente (acceso, suono, volume) tornano com'erano alla fine."""
    nome = "clic uscendo dall'editor"
    con_griglia = [b for b in brani if leggi(f"{base}/api/schede/{b['id']}")["griglia"]]  # type: ignore[index]
    if not con_griglia:
        return (nome, False, "nessuna scheda con griglia")
    titolo = con_griglia[0]["titolo"]
    prima = leggi(f"{base}/api/lettore")["clic"]  # type: ignore[index]
    _apri_scheda(pagina, titolo)
    try:
        clic = pagina.get_by_role("button", name="clic sui battiti", exact=True)
        if not prima["acceso"]:
            clic.click()
        if not aspetta_stato(pagina, "s.clic.acceso === true"):
            return _fallita(pagina, cartella, base, nome, f"{titolo}: l'icona non accende il clic")
        pagina.screenshot(path=cartella / "clic-uscendo.png")
        pagina.get_by_role("button", name="Chiudi").click()
        if not aspetta_stato(pagina, "s.clic.acceso === false"):
            return _fallita(pagina, cartella, base, nome, f"{titolo}: uscendo il clic resta acceso")
    except PlaywrightTimeout as exc:
        return _fallita(pagina, cartella, base, nome, f"{titolo}: {_messaggio(exc)}")
    finally:
        _chiudi_scheda(pagina)
        pagina.evaluate(
            "c => fetch('/api/lettore/clic', {method: 'POST', headers: {'Content-Type': "
            "'application/json'}, body: JSON.stringify(c)})",
            prima,
        )
    return (nome, True, f"{titolo}: acceso nell'editor, spento uscendo; scelte di prima rimesse")


def prova_scorciatoie_editor(pagina: Page, cartella: Path, base: str, titolo: str) -> Esito:
    """L'icona «?» dell'editor (e il tasto ?) apre Impostazioni → Scorciatoie sul gruppo
    dell'editor; Indietro torna all'editor con le modifiche non salvate. La prova non salva."""
    nome = "scorciatoie dell'editor"
    _apri_scheda(pagina, titolo)
    titolo_pagina = pagina.get_by_role("heading", name="Impostazioni", level=1)
    gruppo = pagina.locator("#imp-scorciatoie-editor-onda")
    come = "modifica"
    try:
        pagina.get_by_label("loop (ms)").fill("37")
        pagina.locator(".non-salvata").wait_for(timeout=ATTESA_S * 1000)
        for come in ("icona", "tasto ?"):
            if come == "icona":
                pagina.get_by_role("button", name="Scorciatoie", exact=True).click()
            else:
                pagina.mouse.move(5, 5)
                pagina.evaluate("document.activeElement?.blur()")
                pagina.keyboard.press("?")
            titolo_pagina.wait_for(timeout=ATTESA_S * 1000)
            expect(gruppo).to_have_attribute("data-arrivo", "")
            pagina.wait_for_function(
                "g => g.getBoundingClientRect().top < innerHeight / 3",
                arg=gruppo.element_handle(),
                timeout=ATTESA_S * 1000,
            )
            pagina.screenshot(path=cartella / "scorciatoie-editor.png")
            pagina.get_by_label("Indietro").click()
            pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
            expect(pagina.locator(".non-salvata")).to_be_visible()
            expect(titolo_pagina).to_have_count(0)
    except (PlaywrightTimeout, AssertionError) as exc:
        return _fallita(pagina, cartella, base, nome, f"{titolo} ({come}): {_messaggio(exc)}")
    finally:
        _chiudi_scheda(pagina)
    return (nome, True, f"{titolo}: icona e tasto ? sul gruppo dell'editor, Indietro riprende")


def prova_play_editor(pagina: Page, cartella: Path, base: str, brani: list[dict]) -> Esito:
    """Su ogni brano con scheda, nell'editor: il pulsante Play/Pausa suona e ferma il brano
    dell'editor (da fermo, e con un altro brano nel lettore); il doppio clic sull'onda lo fa
    suonare in adaptive da lì, nella sezione cliccata, entro la tolleranza dell'aggancio."""
    nome = "play nell'editor"
    modalita_prima = leggi(f"{base}/api/lettore")["modalita"]  # type: ignore[index]
    righe = []
    try:
        for i, brano in enumerate(brani):
            titolo, id_ = brano["titolo"], brano["id"]
            scheda = leggi(f"{base}/api/schede/{id_}")
            sezioni = scheda["sezioni"]  # type: ignore[index]
            durata = scheda["durata_s"]  # type: ignore[index]
            if i == 0:
                _azione(pagina, "stop")
                aspetta_stato(pagina, "s.trasporto === 'fermo'")
            # dal secondo brano il lettore ha ancora il brano di prima (in pausa)
            _apri_scheda(pagina, titolo)
            play = pagina.locator(".play-editor")
            play.click()
            if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.id === {id_!r}"):
                return _fallita(pagina, cartella, base, nome, f"{titolo}: Play non lo fa suonare")
            expect(play).to_have_attribute("aria-label", "Pausa")
            play.click()
            if not aspetta_stato(pagina, "s.trasporto === 'pausa'"):
                return _fallita(pagina, cartella, base, nome, f"{titolo}: Pausa non lo ferma")
            expect(play).to_have_attribute("aria-label", "Play")
            # doppio clic a metà della sezione più lunga, partendo da plain
            _azione(pagina, "modalita", {"modalita": "plain"})
            aspetta_stato(pagina, "s.modalita === 'plain'")
            fini = [s["inizio_s"] for s in sezioni[1:]] + [scheda["fine_s"]]  # type: ignore[index]
            j = max(range(len(sezioni)), key=lambda n: fini[n] - sezioni[n]["inizio_s"])
            t = (sezioni[j]["inizio_s"] + fini[j]) / 2
            piano = pagina.locator(".onda-piano")
            box = piano.bounding_box()
            assert box is not None
            pixel = box["width"] / durata
            for s in sezioni:
                for limite in (s["inizio_s"], s["pre_s"]):
                    if limite is not None and abs(limite - t) * pixel < 12:
                        t += 20 / pixel
            pagina.locator(".onda-scorri").evaluate(
                "(e, x) => { e.scrollLeft = x }", max(0, t * pixel - 400)
            )
            box = piano.bounding_box()
            assert box is not None
            pagina.mouse.dblclick(box["x"] + t * pixel, box["y"] + box["height"] * 0.7)
            # l'aggancio porta il punto alla battuta più vicina: al massimo mezza battuta
            griglia = scheda["griglia"]  # type: ignore[index]
            barre = [60 / m["bpm"] * m["battiti"] for m in griglia["marcatori"]] if griglia else [0]
            tolleranza = max(barre) / 2 + 0.3
            stato = aspetta_stato(
                pagina,
                f"s.trasporto === 'suona' && s.brano?.id === {id_!r} && s.modalita === 'adaptive'",
            )
            if not stato:
                return _fallita(pagina, cartella, base, nome, f"{titolo}: il doppio clic non suona")
            pagina.screenshot(path=cartella / "play-editor.png")
            if not (t - tolleranza <= stato["posizione_s"] <= t + tolleranza + ATTESA_S):
                return _fallita(
                    pagina,
                    cartella,
                    base,
                    nome,
                    f"{titolo}: cliccato a {t:.1f} s (±{tolleranza:.1f}), suona da "
                    f"{stato['posizione_s']:.1f} s",
                )
            if stato["sezione"] != j:
                return _fallita(
                    pagina,
                    cartella,
                    base,
                    nome,
                    f"{titolo}: suona la sezione {stato['sezione']}, non {j}",
                )
            expect(play).to_have_attribute("aria-label", "Pausa")
            play.click()
            aspetta_stato(pagina, "s.trasporto === 'pausa'")
            _chiudi_scheda(pagina)
            righe.append(f"{titolo} da {t:.1f} s in {sezioni[j]['nome']}")
    except (PlaywrightTimeout, AssertionError) as exc:
        return _fallita(pagina, cartella, base, nome, _messaggio(exc))
    finally:
        _chiudi_scheda(pagina)
        _azione(pagina, "stop")
        _azione(pagina, "modalita", {"modalita": modalita_prima})
        aspetta_stato(pagina, f"s.modalita === {modalita_prima!r}")
    return (nome, bool(righe), "; ".join(righe) or "nessun brano con scheda")


def prova_temi(pagina: Page, cartella: Path, base: str) -> Esito:
    """Impostazioni → Temi: ogni tema scelto mette il suo `data-tema` su <html> (e lo salva sul
    server), la scelta sopravvive a una ricarica, l'interruttore delle decorazioni mette
    `data-decorazioni="no"`, il tema Personale ha tre colori. Alla fine le preferenze dell'utente
    tornano com'erano."""
    nome = "temi"
    prima = leggi(f"{base}/api/predefiniti")
    attributo = "document.documentElement.getAttribute"
    region = pagina.get_by_role("region", name="Temi")
    schede = region.locator("button.tema-scheda")

    def sul_server(chiave: str, valore: object) -> bool:
        scadenza = time.monotonic() + ATTESA_S
        while time.monotonic() < scadenza:
            if leggi(f"{base}/api/predefiniti")[chiave] == valore:  # type: ignore[index]
                return True
            time.sleep(0.2)
        return False

    def apri_temi() -> None:
        pagina.get_by_role("button", name="Impostazioni", exact=True).click()
        pagina.get_by_role("navigation", name="Sezioni delle impostazioni").get_by_role(
            "link", name="Temi"
        ).click()
        schede.first.wait_for(timeout=ATTESA_S * 1000)

    try:
        apri_temi()
        visti: dict[str, str] = {}
        sfondi = set()
        for i in range(schede.count()):
            scheda = schede.nth(i)
            etichetta = scheda.locator(".tema-nome").inner_text().split("\n")[0].strip()
            scheda.click()
            expect(scheda).to_have_attribute("aria-pressed", "true")
            tema = pagina.evaluate(f"{attributo}('data-tema')")
            sfondi.add(
                pagina.evaluate(
                    "getComputedStyle(document.documentElement).getPropertyValue('--notte').trim()"
                )
            )
            if tema in visti.values() or not sul_server("tema", tema):
                return _fallita(
                    pagina, cartella, base, nome, f"«{etichetta}» dà data-tema={tema} ({visti})"
                )
            visti[etichetta] = tema
            pagina.screenshot(path=cartella / f"tema-{tema}.png")
        if len(sfondi) < 2:
            return _fallita(
                pagina, cartella, base, nome, f"tutti i temi hanno lo stesso sfondo {sfondi}"
            )
        # sopravvive a una ricarica
        scelto = pagina.evaluate(f"{attributo}('data-tema')")
        pagina.reload()
        pagina.wait_for_load_state("networkidle")
        pagina.wait_for_function(
            "t => document.documentElement.getAttribute('data-tema') === t",
            arg=scelto,
            timeout=ATTESA_S * 1000,
        )
        # decorazioni: spente mettono data-decorazioni="no", accese lo tolgono
        apri_temi()
        decorazioni = region.get_by_role("checkbox")
        for acceso in (not decorazioni.is_checked(), decorazioni.is_checked()):
            decorazioni.set_checked(acceso)
            atteso = None if acceso else "no"
            try:
                pagina.wait_for_function(
                    f"a => {attributo}('data-decorazioni') === a",
                    arg=atteso,
                    timeout=ATTESA_S * 1000,
                )
            except PlaywrightTimeout:
                trovato = pagina.evaluate(f"{attributo}('data-decorazioni')")
                return _fallita(
                    pagina,
                    cartella,
                    base,
                    nome,
                    f"decorazioni {'accese' if acceso else 'spente'}: data-decorazioni "
                    f"{trovato!r} invece di {atteso!r}",
                )
            if not sul_server("decorazioni", acceso):
                return _fallita(pagina, cartella, base, nome, f"decorazioni={acceso} non salvate")
        # tema personale: tre colori che cambiano i token
        region.locator("button.tema-scheda", has_text="Personale").first.click()
        token = "getComputedStyle(document.documentElement).getPropertyValue('--notte').trim()"
        letti = []
        for fondo in ("#0f1a2b", "#2b0f1a"):
            region.get_by_label("Colore fondo del tema Personale").fill(fondo)
            pagina.wait_for_timeout(300)
            letti.append(pagina.evaluate(token))
        region.get_by_label("Colore primario del tema Personale").fill("#ff00aa")
        region.get_by_label("Colore secondario del tema Personale").fill("#00ffaa")
        pagina.screenshot(path=cartella / "tema-personale.png")
        if (
            pagina.evaluate(f"{attributo}('data-tema')") != "personale"
            or len(set(letti)) != 2
            or not pagina.evaluate("document.getElementById('tema-personale')?.textContent")
        ):
            return _fallita(pagina, cartella, base, nome, f"Personale: --notte {letti}")
        if not sul_server(
            "colori_personali", {"fondo": "#2b0f1a", "primario": "#ff00aa", "secondario": "#00ffaa"}
        ):
            return _fallita(pagina, cartella, base, nome, "i tre colori personali non sono salvati")
    except (PlaywrightTimeout, AssertionError) as exc:
        return _fallita(pagina, cartella, base, nome, _messaggio(exc))
    finally:
        pagina.wait_for_timeout(
            800
        )  # un salvataggio dei colori ancora in attesa non deve battere il ripristino
        _json(base, "/api/predefiniti", "PUT", prima)
        pagina.reload()
        pagina.wait_for_load_state("networkidle")
    try:
        pagina.wait_for_function(
            "t => document.documentElement.getAttribute('data-tema') === t",
            arg=prima["tema"],  # type: ignore[index]
            timeout=ATTESA_S * 1000,
        )
    except PlaywrightTimeout:
        return _fallita(pagina, cartella, base, nome, "il tema dell'utente non torna dopo la prova")
    return (
        nome,
        True,
        f"{len(visti)} temi ({', '.join(visti.values())}), ricarica, decorazioni, Personale a "
        f"tre colori; tema «{prima['tema']}» rimesso",  # type: ignore[index]
    )


NOME_PROVA_MODIFICA = "Prova modifica soundboard"


def prova_pagina_soundboard(pagina: Page, cartella: Path, base: str) -> Esito:
    """F1 della pagina soundboard, su una soundboard di prova (creata ed eliminata dalla prova):
    l'interruttore Suona/Modifica è sempre lì; in Suona il tasto di un riquadro suona, in Modifica
    no; Mod+D duplica, Canc elimina con un avviso e Annulla riporta il suono, Mod+Z disfa la
    copia."""
    nome = "pagina soundboard"
    id_ = None
    premuti: list[str] = []

    def ascolta(richiesta: object) -> None:
        if "/premi/" in richiesta.url:  # type: ignore[attr-defined]
            premuti.append(richiesta.url)  # type: ignore[attr-defined]

    def suoni() -> int:
        return len(_json(base, f"/api/soundboard/{id_}")["suoni"])  # type: ignore[index]

    def aspetta_suoni(quanti: int) -> bool:
        for _ in range(20):  # il salvataggio sul server segue il gesto di un attimo
            if suoni() == quanti:
                return True
            time.sleep(0.2)
        return False

    try:
        tavola = _json(
            base, "/api/soundboard", "POST", {"nome": NOME_PROVA_MODIFICA, "ambientazione": "Prova"}
        )
        id_ = tavola["id"]  # type: ignore[index]
        tavola["suoni"] = [  # type: ignore[index]
            {
                "id": f"s{i}",
                "nome": titolo,
                "tipo": "colpo",
                "gruppo": "Suoni",
                "varianti": [],
                "volume": 0.8,
                "dissolvenza_ms": 0,
                "intervallo_s": None,
                "icona": None,
                "colore": None,
                "immagine": None,
                "tasto": str(i),
            }
            for i, titolo in enumerate(["Vento", "Pioggia", "Tuono"], start=1)
        ]
        _json(base, f"/api/soundboard/{id_}", "PUT", tavola)
        pagina.reload()  # l'interfaccia rilegge le soundboard solo all'avvio
        pagina.wait_for_load_state("networkidle")
        _apri_soundboard(pagina, NOME_PROVA_MODIFICA)
        pagina.on("request", ascolta)
        momento = pagina.get_by_role("group", name="Momento")
        suona = momento.get_by_role("button", name="Suona", exact=True)
        modifica = momento.get_by_role("button", name="Modifica", exact=True)
        expect(suona).to_have_attribute("aria-pressed", "true")
        # in Suona il tasto 2 lancia la pioggia
        pagina.keyboard.press("2")
        for _ in range(15):
            if premuti:
                break
            time.sleep(0.2)
        if not premuti:
            return _fallita(pagina, cartella, base, nome, "in Suona il tasto 2 non lancia il suono")
        premuti.clear()
        # Mod+E: in Modifica i tasti dei riquadri sono spenti e compare la barra con Annulla
        pagina.keyboard.press("Control+e")
        expect(modifica).to_have_attribute("aria-pressed", "true")
        expect(pagina.get_by_role("button", name="Annulla", exact=True)).to_be_disabled()
        pagina.keyboard.press("2")
        time.sleep(0.6)
        if premuti:
            return _fallita(
                pagina, cartella, base, nome, f"in Modifica il tasto 2 suona: {premuti}"
            )
        # un clic seleziona e apre l'Ispettore; Mod+D duplica
        pagina.locator(".riquadro", has_text="Vento").get_by_role("button").first.click()
        expect(pagina.get_by_role("complementary", name="Impostazioni di Vento")).to_be_visible()
        pagina.keyboard.press("Control+d")
        if not aspetta_suoni(4):
            return _fallita(pagina, cartella, base, nome, f"Mod+D non duplica: {suoni()} suoni")
        expect(
            pagina.get_by_role("complementary", name="Impostazioni di Vento copia")
        ).to_be_visible()
        # Canc elimina la copia senza chiedere: avviso con Annulla, e Annulla la riporta
        pagina.keyboard.press("Delete")
        avviso = pagina.get_by_role("status").filter(has_text="Eliminato «Vento copia»")
        expect(avviso).to_be_visible()
        if not aspetta_suoni(3):
            return _fallita(pagina, cartella, base, nome, "Canc non elimina il suono")
        pagina.screenshot(path=cartella / "pagina-soundboard.png")
        avviso.get_by_role("button", name="Annulla").click()
        if not aspetta_suoni(4):
            return _fallita(
                pagina, cartella, base, nome, "Annulla dell'avviso non riporta il suono"
            )
        # Mod+Z disfa la duplicazione
        pagina.keyboard.press("Control+z")
        if not aspetta_suoni(3):
            return _fallita(pagina, cartella, base, nome, "Mod+Z non disfa la copia")
        pagina.keyboard.press("Control+e")
        expect(suona).to_have_attribute("aria-pressed", "true")
    except (PlaywrightTimeout, AssertionError) as exc:
        return _fallita(pagina, cartella, base, nome, _messaggio(exc))
    finally:
        pagina.remove_listener("request", ascolta)
        if id_:
            _json(base, f"/api/soundboard/{id_}", "DELETE")
        pagina.reload()
        pagina.wait_for_load_state("networkidle")
    return (
        nome,
        True,
        "interruttore Suona/Modifica, tasti spenti in Modifica, Mod+D duplica, Canc elimina con "
        "Annulla, Mod+Z disfa",
    )


NOME_PROVA_ICONE = "Prova icone suoni"


def prova_icone_soundboard(pagina: Page, cartella: Path, base: str) -> Esito:
    """Una soundboard di prova (creata ed eliminata dalla prova, le soundboard dell'utente non si
    toccano) con un suono «Lupi nel bosco»: in Modifica la ricerca «lupo» trova icone, sceglierne
    una fa comparire il gettone sul riquadro e la salva; «Togli l'icona» lo toglie."""
    nome = "icone soundboard"
    id_ = None
    riquadro = pagina.locator(".riquadro", has_text="Lupi nel bosco")
    gettone = riquadro.locator(".gettone")
    try:
        tavola = _json(
            base, "/api/soundboard", "POST", {"nome": NOME_PROVA_ICONE, "ambientazione": "Prova"}
        )
        id_ = tavola["id"]  # type: ignore[index]
        tavola["suoni"] = [  # type: ignore[index]
            {
                "id": "lupi",
                "nome": "Lupi nel bosco",
                "tipo": "loop",
                "gruppo": "Suoni",
                "varianti": [],
                "volume": 0.8,
                "dissolvenza_ms": 0,
                "intervallo_s": None,
                "icona": None,
                "colore": None,
                "immagine": None,
            }
        ]
        _json(base, f"/api/soundboard/{id_}", "PUT", tavola)
        pagina.reload()  # l'interfaccia rilegge le soundboard solo all'avvio
        pagina.wait_for_load_state("networkidle")
        _apri_soundboard(pagina, NOME_PROVA_ICONE)
        pagina.get_by_role("button", name="Modifica", exact=True).click()
        riquadro.get_by_role("button").first.click()
        pannello = pagina.get_by_role("complementary", name="Impostazioni di Lupi nel bosco")
        expect(gettone).to_have_count(0)
        pannello.locator("details.aspetto summary").click()  # l'aspetto è chiuso finché non serve
        cerca = pannello.get_by_label("Cerca un'icona")
        cerca.fill("xyzqw")
        expect(pannello.get_by_text("Nessuna icona per")).to_be_visible()
        cerca.fill("lupo")
        icone = pannello.get_by_role("radiogroup", name="Icone").locator("label.icona-scelta")
        expect(icone.first).to_be_visible()
        quante = icone.count()
        pagina.screenshot(path=cartella / "icone-soundboard.png")
        icone.first.click()
        expect(gettone).to_have_count(1)
        expect(riquadro).to_have_class(re.compile(r"\bcon-gettone\b"))
        scelta = None
        for _ in range(15):  # il salvataggio sul server segue la scelta di un attimo
            scelta = _json(base, f"/api/soundboard/{id_}")["suoni"][0]["icona"]  # type: ignore[index]
            if scelta:
                break
            time.sleep(0.2)
        pagina.screenshot(path=cartella / "icone-soundboard.png")
        pannello.get_by_role("button", name="Togli l'icona").click()
        expect(gettone).to_have_count(0)
    except (PlaywrightTimeout, AssertionError) as exc:
        return _fallita(pagina, cartella, base, nome, _messaggio(exc))
    finally:
        if id_:
            _json(base, f"/api/soundboard/{id_}", "DELETE")
        pagina.reload()
        pagina.wait_for_load_state("networkidle")
    if not scelta:
        return _fallita(pagina, cartella, base, nome, "l'icona scelta non arriva al server")
    return (
        nome,
        True,
        f"«lupo» trova {quante} icone, scelta {scelta}: gettone sul riquadro e sul server",
    )


def prova_swipe(pagina: Page, cartella: Path, base: str, album: str) -> Esito:
    """Un evento rotella con deltaX deciso, fuori dall'onda, va indietro nella navigazione; il
    contrario va avanti; uno piccolo non fa niente."""
    nome = "swipe"
    pagina.get_by_role("button", name="Album", exact=True).first.click()
    indietro, avanti = pagina.get_by_label("Indietro"), pagina.get_by_label("Avanti")
    titolo = pagina.locator("h1", has_text=album)
    try:
        pagina.get_by_role("button", name=album).first.click()
        titolo.wait_for(timeout=ATTESA_S * 1000)
        expect(indietro).to_be_enabled()
        pagina.mouse.move(800, 400)
        pagina.mouse.wheel(-20, 0)
        pagina.wait_for_timeout(500)
        piccolo = titolo.count()
        pagina.wait_for_timeout(400)
        pagina.mouse.wheel(-160, 0)
        expect(titolo).to_have_count(0)
        expect(avanti).to_be_enabled()
        pagina.screenshot(path=cartella / "swipe.png")
        pagina.wait_for_timeout(500)
        pagina.mouse.wheel(160, 0)
        titolo.wait_for(timeout=ATTESA_S * 1000)
    except (PlaywrightTimeout, AssertionError) as exc:
        return _fallita(pagina, cartella, base, nome, f"{album}: {_messaggio(exc)}")
    if not piccolo:
        return _fallita(pagina, cartella, base, nome, f"{album}: un deltaX di 20 px ha navigato")
    return (nome, True, f"{album}: -160 px indietro, +160 px avanti, 20 px niente")


def _aspetta_lettore(base: str, condizione: Callable[[dict], bool], attesa_s: float) -> dict | None:
    """Lo stato del lettore appena soddisfa la condizione, o None allo scadere dell'attesa."""
    scadenza = time.monotonic() + attesa_s
    while time.monotonic() < scadenza:
        try:
            stato = leggi(f"{base}/api/lettore")
        except OSError:
            stato = None
        if stato and condizione(stato):  # type: ignore[arg-type]
            return stato  # type: ignore[return-value]
        time.sleep(0.2)
    return None


def prova_ripresa(base: str, brani: list[dict]) -> tuple[Esito, str]:
    """Chiude l'app come Cmd+Q e la riapre (senza audio): si ritrovano ultimo brano, coda,
    posizione, pausa (mai a suonare da soli) e volume. La porta cambia a ogni avvio: restituisce
    anche la base da usare dopo. In fondo rimette volume 1 e ferma, così la prossima apertura non
    parte da un volume basso."""
    nome = "ripresa all'avvio"
    lunghi = sorted((b for b in brani if b["durata_s"] > 8), key=lambda b: b["durata_s"])
    if len(lunghi) < 2:
        return (nome, False, "servono due brani più lunghi di 8 s"), base
    primo, secondo = lunghi[0], lunghi[1]
    posizione = round(secondo["durata_s"] / 3, 3)  # non su un secondo tondo
    _json(base, "/api/lettore/modalita", "POST", {"modalita": "plain"})
    _json(
        base, "/api/lettore/suona-coda", "POST", {"ids": [primo["id"], secondo["id"]], "indice": 1}
    )
    if not _aspetta_lettore(base, lambda s: s["trasporto"] == "suona", ATTESA_S):
        return (nome, False, "il brano non suona, niente da ritrovare"), base
    # in pausa prima di scegliere il punto: la testina resta esattamente lì
    _json(base, "/api/lettore/pausa", "POST", {})
    _json(base, "/api/lettore/posizione", "POST", {"secondi": posizione})
    _json(base, "/api/lettore/volume", "POST", {"volume": 0.5})
    if not _aspetta_lettore(base, lambda s: abs(s["posizione_s"] - posizione) < 0.05, ATTESA_S):
        return (nome, False, "la testina non si sposta"), base
    chiudi_app()  # salva alla chiusura, come Cmd+Q
    subprocess.run(
        ["open", "-n", "-a", str(INSTALLATA), "--env", "LETTORE_MOTORE_SENZA_AUDIO=1"], check=True
    )
    _, nuova = aspetta_server()
    if _aspetta_lettore(nuova, lambda s: s["trasporto"] == "pausa", ATTESA_S) is None:
        ultimo = leggi(f"{nuova}/api/lettore")
        return (nome, False, f"non torna in pausa; {riassunto(ultimo)}"), nuova  # type: ignore[arg-type]
    time.sleep(1.5)  # mai partire da solo
    stato: dict = leggi(f"{nuova}/api/lettore")  # type: ignore[assignment]
    coda = [b["id"] for b in stato["coda"]]
    errori = []
    if stato["trasporto"] != "pausa":
        errori.append(f"trasporto {stato['trasporto']}")
    if (stato["brano"] or {}).get("id") != secondo["id"]:
        errori.append("brano diverso")
    if abs(stato["posizione_s"] - posizione) > 0.05:
        errori.append(f"posizione {stato['posizione_s']} invece di {posizione}")
    if coda != [primo["id"], secondo["id"]] or stato["indice_coda"] != 1:
        errori.append(f"coda {coda} indice {stato['indice_coda']}")
    if stato["volume"] != 0.5:
        errori.append(f"volume {stato['volume']}")
    _json(nuova, "/api/lettore/volume", "POST", {"volume": 1.0})
    _json(nuova, "/api/lettore/stop", "POST", {})
    dettaglio = "; ".join(errori) or f"{secondo['titolo']} a {posizione} s in pausa, coda e volume"
    return (nome, not errori, dettaglio), nuova


def main(cartella: Path) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # le LETTORE_* dello sviluppo (.claude/settings.json) arriverebbero all'app attraverso
    # open e osascript: senza, l'app usa le cartelle di un doppio clic
    for chiave in [k for k in os.environ if k.startswith("LETTORE_")]:
        del os.environ[chiave]
    cartella.mkdir(parents=True, exist_ok=True)
    richiedi_app_chiusa()
    # senza audio: Pd parte con -noaudio, nessun suono dalle casse
    subprocess.run(
        ["open", "-n", "-a", str(INSTALLATA), "--env", "LETTORE_MOTORE_SENZA_AUDIO=1"], check=True
    )
    esiti: list[tuple[str, bool, str]] = []
    base = ""
    try:
        _, base = aspetta_server()
        stato = leggi(f"{base}/api/lettore")
        motore = stato["motore"]["stato"]  # type: ignore[index]
        esiti.append(("motore", motore == "attivo", motore))
        pd = pd_in_uso()
        esiti.append(("Pd del pacchetto", pd.startswith(f"{INSTALLATA}/Contents/"), pd))
        album = leggi(f"{base}/api/album")
        titoli = [a["titolo"] for a in album]  # type: ignore[union-attr,index]
        esiti.append(("album", len(titoli) > 0, ", ".join(titoli)))
        brani = leggi(f"{base}/api/brani")
        tutte_le_schede = [b for b in brani if b["ha_scheda"]]  # type: ignore[union-attr,index]
        titoli_schede = ", ".join(b["titolo"] for b in tutte_le_schede)
        esiti.append(("brani adaptive", len(tutte_le_schede) > 0, titoli_schede))
        con_scheda = schede_di_prova(
            tutte_le_schede, tutte=os.environ.get("PROVA_TUTTE_LE_SCHEDE") == "1"
        )
        adaptive = [b["titolo"] for b in con_scheda]
        with sync_playwright() as p:
            # muto per prudenza: dalle casse non deve uscire niente (il motore gira senza audio)
            browser = p.chromium.launch(headless=True, args=["--mute-audio"])
            pagina = browser.new_page(viewport={"width": 1400, "height": 860})
            pagina.goto(base)
            pagina.wait_for_load_state("networkidle")
            pagina.screenshot(path=cartella / "album.png")
            senza = pagina.evaluate(
                "[...document.querySelectorAll('.griglia .copertina.vuota')].length"
            )
            esiti.append(("copertine", True, f"{senza} album senza immagine"))
            for a in album:  # type: ignore[union-attr]
                pagina.get_by_role("button", name=a["titolo"]).first.click()  # type: ignore[index]
                pagina.wait_for_load_state("networkidle")
                nome = "".join(c if c.isalnum() else "-" for c in a["titolo"])  # type: ignore[index]
                pagina.screenshot(path=cartella / f"album-{nome}.png", full_page=True)
                pagina.get_by_label("Indietro").click()
            esiti.append(prova_suona(pagina, cartella))
            esiti.append(prova_muto(pagina, cartella))
            esiti.append(prova_dissolvenza_al_volo(pagina, cartella))
            esiti.append(prova_ripetizione(pagina, cartella, brani))  # type: ignore[arg-type]
            esiti.append(prova_casuale_e_coda(pagina, cartella, base, brani))  # type: ignore[arg-type]
            esiti.append(prova_scheda(pagina, cartella, adaptive))
            esiti.append(prova_anteprima(pagina, cartella, brani))  # type: ignore[arg-type]
            if con_scheda:
                esiti.append(prova_modalita(pagina, cartella, con_scheda[0]))
                esiti.append(prova_scheda_corrente(pagina, cartella, con_scheda[0]))
                esiti.append(prova_vai_da_brano(pagina, cartella, base, con_scheda[0]))
                esiti.append(prova_doppio_clic(pagina, cartella, base, adaptive[0]))
                esiti.append(prova_altezza_onda(pagina, cartella, adaptive[0]))
                esiti.append(prova_griglia_proposta(pagina, cartella, base, con_scheda))
                esiti.append(prova_metronomo(pagina, cartella, base, con_scheda))
                esiti.append(prova_salto_netto(pagina, cartella, adaptive[0]))
                esiti.append(prova_avanzate(pagina, cartella, adaptive[0]))
                esiti.append(prova_annulla(pagina, cartella, adaptive[0]))
                esiti.append(prova_salva(pagina, cartella, adaptive[0]))
                esiti.append(prova_sezioni_onda(pagina, cartella, base, con_scheda[0]))
                esiti.append(prova_evidenziazioni(pagina, cartella, base, con_scheda))
                esiti.append(prova_aiuto(pagina, cartella, adaptive[0]))
                esiti.append(prova_sposta_griglia(pagina, cartella, con_scheda[0]))
                esiti.append(prova_sposta_battuta(pagina, cartella, base, con_scheda[0]))
                esiti.append(prova_marcatori(pagina, cartella, base, con_scheda))
                esiti.append(prova_marcatori_selezione(pagina, cartella, base, con_scheda))
                esiti.append(prova_nomi_standard(pagina, cartella, base, con_scheda))
                esiti.append(prova_analizza_brano(pagina, cartella, base, con_scheda))
                esiti.append(prova_clic_uscendo(pagina, cartella, base, con_scheda))
                esiti.append(prova_scorciatoie_editor(pagina, cartella, base, adaptive[0]))
                esiti.append(prova_play_editor(pagina, cartella, base, con_scheda))
                esiti.append(prova_tratto(pagina, cartella, base, con_scheda))
                esiti.append(prova_sezioni(pagina, cartella, con_scheda))
                esiti.append(prova_frecce(pagina, cartella, con_scheda))
                esiti.append(prova_passaggio(pagina, cartella, con_scheda))
            esiti.append(prova_playlist(pagina, base))
            esiti.append(prova_griglia_playlist(pagina, base, brani))  # type: ignore[arg-type]
            esiti.append(prova_riordina_playlist(pagina, cartella, base, brani))  # type: ignore[arg-type]
            esiti.append(prova_ordina_e_trascina(pagina, cartella, base, brani))  # type: ignore[arg-type]
            esiti.append(prova_sezioni_elenchi(pagina, cartella, base, brani))  # type: ignore[arg-type]
            esiti.append(prova_sottomenu_playlist(pagina, cartella, base, brani))  # type: ignore[arg-type]
            esiti.append(prova_selezione_brani(pagina, cartella, base, brani))  # type: ignore[arg-type]
            esiti.append(prova_swipe(pagina, cartella, base, titoli[0]))
            # in fondo: cambia pagina, e le prove sopra contano su quella lasciata da prova_suona
            esiti.append(prova_soundboard(pagina, cartella))
            esiti.append(prova_soundboard_tutte(pagina, cartella, base))
            esiti.append(prova_impostazioni(pagina, cartella, base))
            esiti.append(prova_predefiniti(pagina, cartella, base))
            esiti.append(prova_audio_pd(pagina, cartella, base))
            esiti.append(prova_temi(pagina, cartella, base))
            esiti.append(prova_cerca_suoni(pagina, cartella, base))
            esiti.append(prova_scaricamento_freesound(pagina, cartella))
            esiti.append(prova_icone_soundboard(pagina, cartella, base))
            esiti.append(prova_pagina_soundboard(pagina, cartella, base))
            esiti.append(prova_nuova_soundboard(pagina, cartella, base))
            browser.close()
        # in fondo: riavvia l'app, e la porta cambia
        esito_ripresa, base = prova_ripresa(base, brani)  # type: ignore[arg-type]
        esiti.append(esito_ripresa)
    finally:
        if base:
            togli_playlist_di_prova(base)
        chiudi_app()
    time.sleep(1)
    rimasti = pd_dell_app()
    esiti.append(("Pd chiuso con l'app", not app_aperta() and not rimasti, "; ".join(rimasti)))
    for nome, ok, dettaglio in esiti:
        sys.stdout.write(f"{'ok' if ok else 'NO':>2}  {nome}: {dettaglio}\n")
    return 0 if all(ok for _, ok, _ in esiti) else 1


def sviluppo(base: str, nomi: list[str], cartella: Path) -> int:
    """Solo le prove dell'interfaccia `nomi`, su un server già acceso (make start-senza-audio)."""
    cartella.mkdir(parents=True, exist_ok=True)
    con_scheda = [b for b in leggi(f"{base}/api/brani") if b["ha_scheda"]]  # type: ignore[union-attr,index]
    prove = {
        "modalita": lambda pg: prova_modalita(pg, cartella, con_scheda[0]),
        "muto": lambda pg: prova_muto(pg, cartella),
        "dissolvenza-al-volo": lambda pg: prova_dissolvenza_al_volo(pg, cartella),
        "ripetizione": lambda pg: prova_ripetizione(pg, cartella, leggi(f"{base}/api/brani")),  # type: ignore[arg-type]
        "casuale-e-coda": lambda pg: prova_casuale_e_coda(
            pg, cartella, base, leggi(f"{base}/api/brani")
        ),  # type: ignore[arg-type]
        "soundboard": lambda pg: prova_soundboard(pg, cartella),
        "soundboard-tutte": lambda pg: prova_soundboard_tutte(pg, cartella, base),
        "cerca-suoni": lambda pg: prova_cerca_suoni(pg, cartella, base),
        "impostazioni": lambda pg: prova_impostazioni(pg, cartella, base),
        "predefiniti": lambda pg: prova_predefiniti(pg, cartella, base),
        "audio-pd": lambda pg: prova_audio_pd(pg, cartella, base),
        "scaricamento-freesound": lambda pg: prova_scaricamento_freesound(pg, cartella),
        "scheda-corrente": lambda pg: prova_scheda_corrente(pg, cartella, con_scheda[0]),
        "riordina-playlist": lambda pg: prova_riordina_playlist(
            pg,
            cartella,
            base,
            leggi(f"{base}/api/brani"),  # type: ignore[arg-type]
        ),
        "ordina-e-trascina": lambda pg: prova_ordina_e_trascina(
            pg,
            cartella,
            base,
            leggi(f"{base}/api/brani"),  # type: ignore[arg-type]
        ),
        "sezioni-elenchi": lambda pg: prova_sezioni_elenchi(
            pg,
            cartella,
            base,
            leggi(f"{base}/api/brani"),  # type: ignore[arg-type]
        ),
        "sottomenu-playlist": lambda pg: prova_sottomenu_playlist(
            pg,
            cartella,
            base,
            leggi(f"{base}/api/brani"),  # type: ignore[arg-type]
        ),
        "selezione-brani": lambda pg: prova_selezione_brani(
            pg,
            cartella,
            base,
            leggi(f"{base}/api/brani"),  # type: ignore[arg-type]
        ),
        "vai": lambda pg: prova_vai_da_brano(pg, cartella, base, con_scheda[0]),
        "altezza-onda": lambda pg: prova_altezza_onda(pg, cartella, con_scheda[0]["titolo"]),
        "sezioni": lambda pg: prova_sezioni(pg, cartella, con_scheda),
        "frecce": lambda pg: prova_frecce(pg, cartella, con_scheda),
        "passaggio": lambda pg: prova_passaggio(pg, cartella, con_scheda),
        "anteprima": lambda pg: prova_anteprima(pg, cartella, leggi(f"{base}/api/brani")),  # type: ignore[arg-type]
        "doppio-clic": lambda pg: prova_doppio_clic(pg, cartella, base, con_scheda[0]["titolo"]),
        "metronomo": lambda pg: prova_metronomo(pg, cartella, base, con_scheda),
        "salto-netto": lambda pg: prova_salto_netto(pg, cartella, con_scheda[0]["titolo"]),
        "avanzate": lambda pg: prova_avanzate(pg, cartella, con_scheda[0]["titolo"]),
        "annulla": lambda pg: prova_annulla(pg, cartella, con_scheda[0]["titolo"]),
        "salva": lambda pg: prova_salva(pg, cartella, con_scheda[0]["titolo"]),
        "sezioni-onda": lambda pg: prova_sezioni_onda(pg, cartella, base, con_scheda[0]),
        "evidenziazioni": lambda pg: prova_evidenziazioni(pg, cartella, base, con_scheda),
        "aiuto": lambda pg: prova_aiuto(pg, cartella, con_scheda[0]["titolo"]),
        "sposta-griglia": lambda pg: prova_sposta_griglia(pg, cartella, con_scheda[0]),
        "sposta-battuta": lambda pg: prova_sposta_battuta(pg, cartella, base, con_scheda[0]),
        "marcatori": lambda pg: prova_marcatori(pg, cartella, base, con_scheda),
        "tratto": lambda pg: prova_tratto(pg, cartella, base, con_scheda),
        "marcatori-selezione": lambda pg: prova_marcatori_selezione(pg, cartella, base, con_scheda),
        "nomi-standard": lambda pg: prova_nomi_standard(pg, cartella, base, con_scheda),
        "analizza-brano": lambda pg: prova_analizza_brano(pg, cartella, base, con_scheda),
        "clic-uscendo": lambda pg: prova_clic_uscendo(pg, cartella, base, con_scheda),
        "scorciatoie-editor": lambda pg: prova_scorciatoie_editor(
            pg, cartella, base, con_scheda[0]["titolo"]
        ),
        "play-editor": lambda pg: prova_play_editor(pg, cartella, base, con_scheda),
        "temi": lambda pg: prova_temi(pg, cartella, base),
        "icone-soundboard": lambda pg: prova_icone_soundboard(pg, cartella, base),
        "pagina-soundboard": lambda pg: prova_pagina_soundboard(pg, cartella, base),
        "swipe": lambda pg: prova_swipe(
            pg,
            cartella,
            base,
            leggi(f"{base}/api/album")[0]["titolo"],  # type: ignore[index]
        ),
    }
    esiti: list[Esito] = []
    with sync_playwright() as p:
        # muto per prudenza: dalle casse non deve uscire niente (il motore gira senza audio)
        browser = p.chromium.launch(headless=True, args=["--mute-audio"])
        pagina = browser.new_page(viewport={"width": 1400, "height": 860})
        pagina.goto(base)
        pagina.wait_for_load_state("networkidle")
        esiti = [prove[n](pagina) for n in nomi]
        browser.close()
    for nome, ok, dettaglio in esiti:
        sys.stdout.write(f"{'ok' if ok else 'NO':>2}  {nome}: {dettaglio}\n")
    return 0 if all(ok for _, ok, _ in esiti) else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--sviluppo":
        # uv run --with playwright python scripts/prova_app_installata.py --sviluppo URL prova...
        sys.exit(sviluppo(sys.argv[2], sys.argv[3:], Path("build/prova-sviluppo")))
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/prova-app")))
