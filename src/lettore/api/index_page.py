"""La pagina `index.html` con il tema scelto già scritto sull'elemento `<html>`.

Se il tema si applicasse solo dopo la risposta di `/api/predefiniti`, all'avvio comparirebbe per
un attimo il tema base. Il server lo scrive nella pagina: il primo disegno ha già i colori giusti.

I valori vengono dal modello `Defaults`, già validato (id noto, colori `#rrggbb`); qui si
ricontrollano comunque e si passano da `html.escape`, perché finiscono dentro l'HTML.
"""

from __future__ import annotations

import html as html_lib
import re

from lettore.domain.defaults import HEX_COLOR, THEMES, Defaults

_HTML_TAG = re.compile(r"<html\b([^>]*)>", re.IGNORECASE)
_PERSONAL = "personale"


def _attributes(defaults: Defaults, existing: str) -> str:
    theme = defaults.tema if defaults.tema in THEMES else "base"
    parts = [f'data-tema="{html_lib.escape(theme)}"']
    if not defaults.decorazioni:
        parts.append('data-decorazioni="no"')
    colours = defaults.colori_personali
    triple = (colours.fondo, colours.primario, colours.secondario)
    if theme == _PERSONAL and all(re.fullmatch(HEX_COLOR, c) for c in triple):
        parts.append(f'data-colori-personali="{html_lib.escape(",".join(triple))}"')
        # l'interfaccia ricava i token dai tre colori: finché non l'ha fatto, il fondo
        # (index.html: `html[data-tema-in-attesa]`) copre il fondo del tema base
        if "style=" not in existing:
            parts.append("data-tema-in-attesa")
            parts.append(f'style="--fondo-attesa:{html_lib.escape(colours.fondo)}"')
    return " ".join(parts)


def render_index(html: str, defaults: Defaults) -> str:
    """`html` con gli attributi del tema sul primo `<html>`; senza quel tag, com'è."""

    def add(match: re.Match[str]) -> str:
        existing = match.group(1)
        return f"<html{existing} {_attributes(defaults, existing)}>"

    return _HTML_TAG.sub(add, html, count=1)
