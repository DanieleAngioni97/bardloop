export type Punto = { x: number; y: number }
type Misura = { larghezza: number; altezza: number }

const MARGINE = 8

/** Quale voce prende il fuoco con un tasto di movimento, tra quelle attive (le spente si saltano); `null` se il tasto non muove. */
export function voceDopoTasto(tasto: string, corrente: number, attive: boolean[]): number | null {
  const indici = attive.flatMap((attiva, i) => (attiva ? [i] : []))
  if (!indici.length) return null
  if (tasto === 'Home') return indici[0]
  if (tasto === 'End') return indici[indici.length - 1]
  if (tasto === 'ArrowDown') return indici.find((i) => i > corrente) ?? indici[0]
  if (tasto === 'ArrowUp') return [...indici].reverse().find((i) => i < corrente) ?? indici[indici.length - 1]
  return null
}

/** Dove aprire una tendina al puntatore senza che esca dalla finestra, come nei menu di sistema. */
export function dentroLaFinestra(puntatore: Punto, menu: Misura, finestra: Misura): Punto {
  const asse = (punto: number, lato: number, limite: number) => {
    if (punto + lato <= limite - MARGINE) return punto
    if (punto - lato >= MARGINE) return punto - lato
    return Math.max(MARGINE, limite - MARGINE - lato)
  }
  return {
    x: asse(puntatore.x, menu.larghezza, finestra.larghezza),
    y: asse(puntatore.y, menu.altezza, finestra.altezza),
  }
}

/** Le voci di una tendina: `menuitem`, ma anche `menuitemradio` e `menuitemcheckbox`. */
export const VOCI_MENU = '[role^="menuitem"]'

export type StatoVoce = { disabled: boolean; ariaDisabled: string | null }

/** La voce fa quello che dice: né spenta del tutto né spenta con `aria-disabled`. */
export function voceAttivabile(v: StatoVoce): boolean {
  return !v.disabled && v.ariaDisabled !== 'true'
}

/**
 * Su quale voce va il fuoco quando la tendina si apre: la prima attivabile; se sono tutte spente,
 * la prima che il fuoco può raggiungere (una voce con `aria-disabled` resta a fuoco, così se ne legge il motivo).
 */
export function voceIniziale(voci: StatoVoce[]): number | null {
  const trovata = voci.findIndex(voceAttivabile)
  if (trovata !== -1) return trovata
  const raggiungibile = voci.findIndex((v) => !v.disabled)
  return raggiungibile === -1 ? null : raggiungibile
}
