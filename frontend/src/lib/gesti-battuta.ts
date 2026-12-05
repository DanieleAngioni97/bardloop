import { battutaIn, inizioBattuta, type Griglia } from './tempo'

/** Pixel di movimento sotto i quali un gesto sulle battute è un clic, non un trascinamento. */
export const SOGLIA_TRASCINAMENTO_PX = 3

/** Entro quanti pixel da una linea di battuta si prende quella battuta. */
export const PRESA_BATTUTA_PX = 8

/** La battuta della linea più vicina a `t` entro la presa, se c'è. */
export function battutaPresa(griglia: Griglia, t: number, pixelAlSecondo: number): number | undefined {
  const n = battutaIn(griglia, t)
  const larga = (inizioBattuta(griglia, n + 1) - inizioBattuta(griglia, n)) * pixelAlSecondo
  // al massimo un quarto della battuta: anche con lo zoom lontano resta spazio per prendere tutta la griglia
  const presa = Math.min(PRESA_BATTUTA_PX, larga / 4)
  // 1e-6 px di margine: 0,4 s a 20 px/s non deve fare 8,000000000000002 e restare fuori
  return [n, n + 1].find((k) => k >= 0 && Math.abs(inizioBattuta(griglia, k) - t) * pixelAlSecondo <= presa + 1e-6)
}

/** La battuta del marcatore di tempo sotto `t`, con la stessa presa del clic. */
export function marcatoreAl(griglia: Griglia, t: number, pixelAlSecondo: number): number | undefined {
  const n = battutaPresa(griglia, t, pixelAlSecondo)
  return n !== undefined && griglia.marcatori.some((m) => m.battuta === n) ? n : undefined
}

/** Vero da quando il puntatore si è allontanato di `SOGLIA_TRASCINAMENTO_PX` da `x0`; poi resta vero. */
export function sogliaDiTrascinamento(x0: number): (x: number) => boolean {
  let oltre = false
  return (x) => (oltre ||= Math.abs(x - x0) >= SOGLIA_TRASCINAMENTO_PX)
}

export type GestoBattuta = {
  muovi: (x: number, alt: boolean) => void
  rilascia: () => void
}

export type OpzioniGestoBattuta = {
  griglia: Griglia
  battuta: number
  xPartenza: number
  /** Alt premuto alla pressione: senza trascinare, toglie il marcatore */
  alt: boolean
  tempoDa: (x: number) => number
  sposta: (n: number, t: number, sola: boolean) => void
  /** Il rombo di un marcatore (non il primo) trascinato senza Alt: stira il tratto fino a lui */
  stira: (n: number, t: number) => void
  scegli: (n: number | null) => void
  togli: (n: number) => void
  /** Clic su una linea senza marcatore: il tratto tra i rombi attorno a quel punto */
  tratto?: (t: number) => void
}

/**
 * Il gesto su una linea di battuta, dalla pressione al rilascio. Sotto la soglia è un clic:
 * sul rombo di un marcatore lo sceglie (con Alt lo toglie), altrove non fa niente. Oltre, sposta: il rombo
 * di un marcatore (non il primo) stira il tratto dal marcatore prima, una linea senza rombo sposta la battuta
 * con le successive (con Alt, solo lei).
 */
export function gestoBattuta(o: OpzioniGestoBattuta): GestoBattuta {
  const oltre = sogliaDiTrascinamento(o.xPartenza)
  let mosso = false
  const haMarcatore = o.griglia.marcatori.some((m) => m.battuta === o.battuta)
  return {
    muovi: (x, alt) => {
      if (!oltre(x)) return
      mosso = true
      if (haMarcatore && o.battuta > 0 && !alt) o.stira(o.battuta, o.tempoDa(x))
      else o.sposta(o.battuta, o.tempoDa(x), alt)
    },
    rilascia: () => {
      if (mosso) return
      if (!haMarcatore) {
        o.scegli(null)
        o.tratto?.(o.tempoDa(o.xPartenza))
      } else if (o.alt && o.battuta > 0) o.togli(o.battuta)
      else o.scegli(o.battuta)
    },
  }
}

export type OpzioniGestoStriscia = {
  xPartenza: number
  tempoDa: (x: number) => number
  /** Oltre la soglia: di quanti secondi spostare tutta la griglia rispetto alla pressione */
  spostaGriglia: (delta_s: number) => void
  /** Clic senza muovere: il tratto tra i due rombi che stanno attorno al punto */
  trattoTra: (t: number) => void
}

/** Il gesto su un punto vuoto della striscia: un clic sceglie il tratto, trascinare sposta la griglia. */
export function gestoStriscia(o: OpzioniGestoStriscia): { muovi: (x: number) => void; rilascia: () => void } {
  const oltre = sogliaDiTrascinamento(o.xPartenza)
  const partenza = o.tempoDa(o.xPartenza)
  let mosso = false
  return {
    muovi: (x) => {
      if (!oltre(x)) return
      mosso = true
      o.spostaGriglia(o.tempoDa(x) - partenza)
    },
    rilascia: () => {
      if (!mosso) o.trattoTra(partenza)
    },
  }
}

export type GestoOnda = {
  muovi: (x: number, shift: boolean) => void
  rilascia: () => void
}

export type OpzioniGestoOnda = {
  /** Maiuscolo alla pressione: un clic estende il tratto dal cursore invece di spostare il cursore */
  estende: boolean
  xPartenza: number
  tempoDa: (x: number) => number
  cursore: (t: number, libero: boolean) => void
  tratto: (tratto: { da: number; a: number }, libero: boolean) => void
  estendi: (t: number) => void
  senzaTratto: () => void
}

/** Pixel di trascinamento oltre cui un clic sull'onda diventa la selezione di un tratto. */
export const SOGLIA_TRATTO_PX = 4

/**
 * Il gesto su un punto vuoto dell'onda, come in Reaper. Clic: il cursore va lì e il tratto si toglie.
 * Maiuscolo+clic: il tratto va dal cursore a lì. Trascinando: si seleziona un tratto (con Maiuscolo
 * premuto, senza aggancio alle battute).
 */
export function gestoOnda(o: OpzioniGestoOnda): GestoOnda {
  const t0 = o.tempoDa(o.xPartenza)
  const lontano = (x: number) => Math.abs(x - o.xPartenza) >= SOGLIA_TRATTO_PX
  let selezionando = false
  if (!o.estende) o.cursore(t0, false)
  return {
    muovi: (x, shift) => {
      if (!selezionando && !lontano(x)) return
      // Maiuscolo+trascina: il cursore va dove si è premuto, senza aggancio, come prima di estendere il tratto
      if (!selezionando && o.estende) o.cursore(t0, true)
      selezionando = true
      const t = o.tempoDa(x)
      o.tratto({ da: Math.min(t, t0), a: Math.max(t, t0) }, shift)
    },
    rilascia: () => {
      if (selezionando) return
      if (o.estende) o.estendi(t0)
      else o.senzaTratto()
    },
  }
}

/** Da tastiera, su un rombo a fuoco: Invio o Spazio lo scelgono, come un clic. */
export function tastoSceglieMarcatore(key: string): boolean {
  return key === 'Enter' || key === ' '
}

/**
 * La pressione che avvia un gesto di trascinamento: tasto sinistro, e su Mac senza Ctrl (Ctrl+clic
 * è il tasto destro, apre il menu). Sugli altri sistemi Ctrl+clic resta un clic normale.
 */
export function eClicSinistro(e: { button: number; ctrlKey: boolean }, sistema: 'mac' | 'altro'): boolean {
  return e.button === 0 && !(e.ctrlKey && sistema === 'mac')
}

/**
 * Segue un trascinamento finché dura: `sposta` a ogni movimento, `lascia` una sola volta alla fine,
 * che arrivi da `pointerup`, `pointercancel` (il browser si prende il gesto) o `lostpointercapture`.
 */
export function seguiTrascinamento(elemento: EventTarget, sposta: (ev: PointerEvent) => void, lascia: () => void): void {
  const fine = ['pointerup', 'pointercancel', 'lostpointercapture']
  const chiudi = () => {
    elemento.removeEventListener('pointermove', sposta as EventListener)
    for (const tipo of fine) elemento.removeEventListener(tipo, chiudi)
    lascia()
  }
  elemento.addEventListener('pointermove', sposta as EventListener)
  for (const tipo of fine) elemento.addEventListener(tipo, chiudi)
}
