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

from installa_app import INSTALLATA, app_aperta, chiudi_app, istanze
from playwright.sync_api import Page, Route, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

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


def leggi(url: str) -> object:
    with urllib.request.urlopen(url, timeout=5) as risposta:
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
    pagina.get_by_role("button", name="Chiudi").click()
    return ("scheda", True, adaptive[0])


def prova_anteprima(pagina: Page, cartella: Path, brani: list[dict]) -> Esito:
    """Nella pagina Brani ogni brano con scheda mostra i box delle sezioni, larghi uguali e tutti
    dentro la colonna Titolo, senza coprire l'album."""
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
                larghezze: box.map(b => b.getBoundingClientRect().width),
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
        elif riga["larghezze"] and max(riga["larghezze"]) - min(riga["larghezze"]) > 1:
            errori.append(f"{b['titolo']}: larghezze diverse {riga['larghezze']}")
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
        for i in [*range(1, sezioni.count()), 0]:
            sezioni.nth(i).click()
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
    return ("sezioni", True, f"{len(adaptive)} brani, ogni sezione e ritorno alla prima")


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

    Il box scelto diventa ambra finché il passaggio aspetta, poi ciano quando il brano nuovo
    suona in quella sezione. L'ultimo brano torna al primo: ognuno fa da A e da B.
    """
    if len(adaptive) < 2:
        return ("passaggio", False, "servono almeno due brani con scheda")
    pagina.get_by_role("button", name="Brani", exact=True).click()
    primo = adaptive[0]
    pagina.get_by_role("button", name=f"Passa a {primo['sezioni'][0]} di {primo['titolo']}").click()
    if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.id === {primo['id']!r}"):
        return ("passaggio", False, f"{primo['titolo']} non arriva a «suona»")
    for brano in [*adaptive[1:], primo]:
        indice = min(1, len(brano["sezioni"]) - 1)
        box = pagina.get_by_role(
            "button", name=f"Passa a {brano['sezioni'][indice]} di {brano['titolo']}"
        )
        box.click()
        try:
            pagina.wait_for_function(
                "b => b.classList.contains('in-attesa')", arg=box.element_handle(), timeout=1500
            )
            attesa = True
        except PlaywrightTimeout:
            attesa = False
        arrivo = (
            f"s.brano?.id === {brano['id']!r} && s.sezione === {indice} && !s.passaggio"
            " && s.adaptive_attivo"
        )
        stato = aspetta_stato(pagina, arrivo)
        if stato is None or not attesa:
            stato = pagina.evaluate("fetch('/api/lettore').then(r => r.json())")
            pagina.screenshot(path=cartella / "passaggio.png")
            motivo = "box non in ambra subito dopo il clic" if attesa is False else "non arrivato"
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
    return ("passaggio", True, f"{len(adaptive)} passaggi, ambra in attesa e ciano all'arrivo")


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

    pagina.get_by_role("button", name="Brani", exact=True).click()
    try:
        apri()
        prima = altezza()
        maniglia = pagina.get_by_role("separator", name="Altezza della forma d'onda")
        box = maniglia.bounding_box()
        assert box is not None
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
        box = maniglia.bounding_box()
        assert box is not None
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


def prova_doppio_clic(pagina: Page, cartella: Path, titolo: str) -> Esito:
    """Doppio clic sulla forma d'onda in pausa: la testina va dove va il cursore, come Reaper."""
    riga = pagina.locator(".elenco-brani .riga:not(.testa)").filter(has_text=titolo).first
    riga.click(button="right")
    pagina.get_by_role("menuitem", name="Modifica scheda adaptive").click()
    try:
        pagina.locator(".editor canvas").first.wait_for(timeout=ATTESA_S * 1000)
        pagina.get_by_role("button", name="Ascolta dal cursore").click()
        if not aspetta_stato(pagina, f"s.trasporto === 'suona' && s.brano?.titolo === {titolo!r}"):
            return ("doppio clic", False, f"{titolo} non arriva a «suona»")
        pagina.get_by_role("button", name="Pausa").click()
        aspetta_stato(pagina, "s.trasporto === 'pausa'")
        vista = pagina.locator(".onda-scorri").bounding_box()
        assert vista is not None
        pagina.mouse.dblclick(vista["x"] + vista["width"] * 0.6, vista["y"] + vista["height"] * 0.7)
        scadenza = time.monotonic() + ATTESA_S
        cursore = testina = ""
        while time.monotonic() < scadenza:
            cursore = pagina.locator(".onda-piano .cursore").evaluate("e => e.style.left")
            testina = pagina.locator(".testina-onda").evaluate("e => e.style.left")
            if abs(float(cursore[:-2]) - float(testina[:-2])) < 2:
                break
            time.sleep(0.2)
        else:
            return ("doppio clic", False, f"in pausa: cursore {cursore}, testina {testina}")
    except PlaywrightTimeout as exc:
        return ("doppio clic", False, f"{titolo}: {exc.message.splitlines()[0]}")
    finally:
        pagina.screenshot(path=cartella / "doppio-clic.png")
    pagina.get_by_role("button", name="Chiudi").click()
    return ("doppio clic", True, f"{titolo}: in pausa la testina segue il cursore")


def prova_playlist(pagina: Page, base: str) -> Esito:
    """Crea una playlist dalla barra, la elimina dal suo menu, controlla che sia sparita."""
    pagina.get_by_role("button", name="Nuova playlist").click()
    pagina.get_by_role("button", name="Elimina playlist").wait_for(timeout=ATTESA_S * 1000)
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
    pagina.get_by_role("button", name="Pausa").click()
    pagina.evaluate(imposta_modalita, prima)
    aspetta_stato(pagina, f"s.modalita === {prima!r}")
    if not cambia:
        return f"{tasto} nell'editor non cambia sezione (da {da})"
    return None


def prova_aiuto(pagina: Page, cartella: Path, titolo: str) -> Esito:
    """La riga di aiuto cambia con ciò che punta il mouse; ? apre le scorciatoie; il registro
    elenca le modifiche e un clic sulla prima torna alla scheda aperta. La prova non salva."""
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
        pagina.keyboard.press("?")
        pannello = pagina.get_by_role("dialog", name="Scorciatoie dell'editor")
        pannello.wait_for(timeout=ATTESA_S * 1000)
        if esito is None and "Nuova sezione al cursore" not in pannello.inner_text():
            esito = ("aiuto", False, "il pannello ? non elenca le scorciatoie dell'editor")
        pagina.screenshot(path=cartella / "aiuto-scorciatoie.png")
        pagina.keyboard.press("?")
        pannello.wait_for(state="detached", timeout=ATTESA_S * 1000)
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
    return esito or ("aiuto", True, f"{titolo}: riga di aiuto, pannello ?, registro")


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
        prima_uno = pagina.get_by_label("prima battuta (s)")
        prima = float(prima_uno.input_value())
        battuta = 60 / float(pagina.get_by_label("BPM").input_value())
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
        trascina_battuta(5, 2, alt=True)
        dopo_sola = rombi.count() - all_inizio
        trascina_battuta(10, 2, alt=False)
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


def prova_soundboard_tutte(pagina: Page, cartella: Path, base: str) -> Esito:
    """Tutte le soundboard a schede dalla voce Soundboard: ognuna c'è, aperta la voce resta
    evidenziata, un'ambientazione nuova crea la sua sezione; poi l'ambientazione torna com'era."""
    tavole = leggi(f"{base}/api/soundboard")
    if not tavole:
        return ("tutte le soundboard", True, "nessuna soundboard da mostrare")
    tavola = tavole[0]  # type: ignore[index]
    nome, prima = tavola["nome"], tavola["ambientazione"]
    griglia = pagina.locator(".vista .griglia")
    voce = pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True)
    campo = pagina.get_by_label("Ambientazione")

    def ambientazione(valore: str) -> None:
        pagina.get_by_role("button", name="Modifica", exact=True).click()
        campo.fill(valore)
        pagina.get_by_role("button", name="Fine", exact=True).click()

    try:
        pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True).click(
            timeout=ATTESA_S * 1000
        )
        for t in tavole:  # type: ignore[union-attr]
            griglia.get_by_role("button", name=t["nome"]).first.wait_for(timeout=ATTESA_S * 1000)
        griglia.get_by_role("button", name=nome).first.click()
        pagina.get_by_role("heading", name=nome, level=1).wait_for(timeout=ATTESA_S * 1000)
        if voce.get_attribute("aria-current") != "page":
            pagina.screenshot(path=cartella / "soundboard-tutte.png")
            return ("tutte le soundboard", False, f"voce Soundboard non evidenziata dentro {nome}")
        ambientazione("Prova app")
        pagina.get_by_role("button", name="Prova app").click(timeout=ATTESA_S * 1000)
        pagina.get_by_role("region", name="Prova app").get_by_role("button", name=nome).wait_for(
            timeout=ATTESA_S * 1000
        )
        pagina.screenshot(path=cartella / "soundboard-tutte.png")
        pagina.get_by_role("region", name="Prova app").get_by_role("button", name=nome).click()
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
        f"{len(tavole)} a schede; in {nome} la voce resta accesa; sezione per ambientazione",  # type: ignore[arg-type]
    )


def prova_cerca_suoni(pagina: Page, cartella: Path, base: str) -> Esito:
    """Il pannello Cerca suoni si apre dalla soundboard: senza chiavi rimanda alle Impostazioni,
    con le chiavi mostra il campo di ricerca. Non cerca davvero: la prova non usa la rete."""
    stato = leggi(f"{base}/api/freesound")
    pannello = pagina.get_by_role("complementary", name="Cerca suoni su Freesound")
    try:
        pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True).click(
            timeout=ATTESA_S * 1000
        )
        pagina.locator(".vista .griglia").get_by_role("button").first.click()
        pagina.get_by_role("button", name="Cerca suoni", exact=True).click(timeout=ATTESA_S * 1000)
        if stato["configurato"]:  # type: ignore[index]
            pannello.get_by_role("searchbox", name="Cosa cerchi").wait_for(timeout=ATTESA_S * 1000)
            atteso = "campo di ricerca"
        else:
            pannello.get_by_role("button", name="Apri Impostazioni").wait_for(
                timeout=ATTESA_S * 1000
            )
            atteso = "senza chiavi rimanda alle Impostazioni"
        pagina.screenshot(path=cartella / "cerca-suoni.png")
        pannello.get_by_role("button", name="Chiudi la ricerca").click()
        pagina.get_by_role("button", name="Impostazioni", exact=True).click()
        pagina.get_by_role("heading", name="Freesound").wait_for(timeout=ATTESA_S * 1000)
        pagina.get_by_role("button", name="Album", exact=True).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "cerca-suoni.png")
        return ("cerca suoni", False, exc.message.splitlines()[0])
    return ("cerca suoni", True, f"pannello aperto ({atteso}); Freesound nelle Impostazioni")


SEZIONI_IMPOSTAZIONI = ["Ascolto", "Libreria", "Soundboard", "Scorciatoie", "Avanzate"]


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
        # la sezione si vede tutta, sotto la barra in alto (l'ultima non può salire di più)
        pagina.wait_for_function(
            "el => { const r = el.getBoundingClientRect(); "
            "const barra = document.querySelector('.barra-alta').getBoundingClientRect(); "
            "return r.top >= barra.bottom && r.bottom <= innerHeight }",
            arg=avanzate.element_handle(),
            timeout=ATTESA_S * 1000,
        )
        riavvia = avanzate.get_by_role("button", name="Riavvia motore")
        larghezza = riavvia.bounding_box()["width"]  # type: ignore[index]
        if larghezza > 300:
            return ("impostazioni", False, f"Riavvia motore largo {larghezza:.0f} px")
        soundboard = pagina.get_by_role("region", name="Soundboard")
        soundboard.get_by_role("heading", name="Freesound").wait_for(timeout=ATTESA_S * 1000)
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
    return ("impostazioni", True, f"indice a 5 sezioni, Avanzate raggiunta; {dettaglio}")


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


ID_PROVA_FREESOUND = 900001


def prova_scaricamento_freesound(pagina: Page, cartella: Path) -> Esito:
    """Peso nei risultati e avanzamento in MB durante lo scaricamento. Freesound è simulato nel
    browser: niente rete, e lo scaricamento finisce con un errore, così nessun suono si aggiunge."""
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
        pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True).click(
            timeout=ATTESA_S * 1000
        )
        pagina.locator(".vista .griglia").get_by_role("button").first.click()
        pagina.get_by_role("button", name="Cerca suoni", exact=True).click(timeout=ATTESA_S * 1000)
        pannello.get_by_role("searchbox", name="Cosa cerchi").fill("pioggia")
        pannello.get_by_role("button", name="Cerca", exact=True).click()
        pannello.get_by_text("41 di prova · 2,4 MB", exact=False).wait_for(timeout=ATTESA_S * 1000)
        pannello.get_by_role("button", name="Scegli").click()
        pannello.get_by_role("button", name="Aggiungi 1 suono alla soundboard").click()
        pannello.get_by_text("1,2 MB di 2,4 MB").wait_for(timeout=ATTESA_S * 1000)
        pannello.get_by_role("button", name="Scarico 1 di 1…").wait_for(timeout=ATTESA_S * 1000)
        pagina.screenshot(path=cartella / "scaricamento-freesound.png")
        sospese[0].fulfill(status=400, json={"detail": "prova: scaricamento interrotto"})
        pannello.get_by_text("Non scaricato: prova: scaricamento interrotto").wait_for(
            timeout=ATTESA_S * 1000
        )
        pannello.get_by_role("button", name="Chiudi la ricerca").click()
        pagina.get_by_role("button", name="Album", exact=True).click()
    except PlaywrightTimeout as exc:
        pagina.screenshot(path=cartella / "scaricamento-freesound.png")
        return ("scaricamento freesound", False, exc.message.splitlines()[0])
    finally:
        for percorso, gestore in finti.items():
            pagina.unroute(re.compile(percorso), gestore)
    return ("scaricamento freesound", True, "peso nei risultati, 1,2 MB di 2,4 MB, Scarico 1 di 1")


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
        pagina.get_by_role("button", name="Fine").wait_for(timeout=ATTESA_S * 1000)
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
        pagina.locator(".sidebar").get_by_role("button", name="Soundboard", exact=True).click(
            timeout=ATTESA_S * 1000
        )
        pagina.locator(".vista .griglia").get_by_role("button", name="Taverna del Drago").click(
            timeout=ATTESA_S * 1000
        )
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


def main(cartella: Path) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # le LETTORE_* dello sviluppo (.claude/settings.json) arriverebbero all'app attraverso
    # open e osascript: senza, l'app usa le cartelle di un doppio clic
    for chiave in [k for k in os.environ if k.startswith("LETTORE_")]:
        del os.environ[chiave]
    cartella.mkdir(parents=True, exist_ok=True)
    chiudi_app()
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
        con_scheda = [b for b in brani if b["ha_scheda"]]  # type: ignore[union-attr,index]
        adaptive = [b["titolo"] for b in con_scheda]
        esiti.append(("brani adaptive", len(adaptive) > 0, ", ".join(adaptive)))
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
            esiti.append(prova_scheda(pagina, cartella, adaptive))
            esiti.append(prova_anteprima(pagina, cartella, brani))  # type: ignore[arg-type]
            if con_scheda:
                esiti.append(prova_modalita(pagina, cartella, con_scheda[0]))
                esiti.append(prova_scheda_corrente(pagina, cartella, con_scheda[0]))
                esiti.append(prova_vai_da_brano(pagina, cartella, base, con_scheda[0]))
                esiti.append(prova_doppio_clic(pagina, cartella, adaptive[0]))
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
                esiti.append(prova_tratto(pagina, cartella, base, con_scheda))
                esiti.append(prova_sezioni(pagina, cartella, con_scheda))
                esiti.append(prova_frecce(pagina, cartella, con_scheda))
                esiti.append(prova_passaggio(pagina, cartella, con_scheda))
            esiti.append(prova_playlist(pagina, base))
            # in fondo: cambia pagina, e le prove sopra contano su quella lasciata da prova_suona
            esiti.append(prova_soundboard(pagina, cartella))
            esiti.append(prova_soundboard_tutte(pagina, cartella, base))
            esiti.append(prova_impostazioni(pagina, cartella, base))
            esiti.append(prova_predefiniti(pagina, cartella, base))
            esiti.append(prova_cerca_suoni(pagina, cartella, base))
            esiti.append(prova_scaricamento_freesound(pagina, cartella))
            esiti.append(prova_nuova_soundboard(pagina, cartella, base))
            browser.close()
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
        "soundboard": lambda pg: prova_soundboard(pg, cartella),
        "soundboard-tutte": lambda pg: prova_soundboard_tutte(pg, cartella, base),
        "cerca-suoni": lambda pg: prova_cerca_suoni(pg, cartella, base),
        "impostazioni": lambda pg: prova_impostazioni(pg, cartella, base),
        "predefiniti": lambda pg: prova_predefiniti(pg, cartella, base),
        "scaricamento-freesound": lambda pg: prova_scaricamento_freesound(pg, cartella),
        "scheda-corrente": lambda pg: prova_scheda_corrente(pg, cartella, con_scheda[0]),
        "vai": lambda pg: prova_vai_da_brano(pg, cartella, base, con_scheda[0]),
        "altezza-onda": lambda pg: prova_altezza_onda(pg, cartella, con_scheda[0]["titolo"]),
        "sezioni": lambda pg: prova_sezioni(pg, cartella, con_scheda),
        "frecce": lambda pg: prova_frecce(pg, cartella, con_scheda),
        "passaggio": lambda pg: prova_passaggio(pg, cartella, con_scheda),
        "anteprima": lambda pg: prova_anteprima(pg, cartella, leggi(f"{base}/api/brani")),  # type: ignore[arg-type]
        "doppio-clic": lambda pg: prova_doppio_clic(pg, cartella, con_scheda[0]["titolo"]),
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
