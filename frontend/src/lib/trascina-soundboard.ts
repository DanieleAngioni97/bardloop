/**
 * Il trascinamento dei riquadri, senza interfaccia: dove cade il puntatore, cosa succederebbe (anteprima)
 * e come cambia la soundboard al rilascio. Le funzioni di spostamento sono quelle di `modifica-soundboard`.
 */
import { duplica, scambia, sposta, suonoVicino, type Direzione } from './modifica-soundboard'
import type { Soundboard } from './soundboard'

export type Rettangolo = { left: number; top: number; right: number; bottom: number }

/** Quello che si può colpire con un trascinamento, con la sua posizione sullo schermo. */
export type Bersaglio =
  | { tipo: 'suono'; id: string; gruppo: string; rett: Rettangolo }
  | { tipo: 'vuota'; gruppo: string; rett: Rettangolo }
  | { tipo: 'testa'; gruppo: string; rett: Rettangolo }
  | { tipo: 'scena'; id: string; rett: Rettangolo }

export type Rilascio =
  /** il riquadro e `con` si scambiano il posto */
  | { tipo: 'scambia'; con: string }
  /** il riquadro va accanto a `riferimento`, prima o dopo */
  | { tipo: 'inserisci'; riferimento: string; prima: boolean }
  /** il riquadro va in fondo al gruppo: `da` dice se si è colpita una cella vuota o l'intestazione */
  | { tipo: 'in-fondo'; gruppo: string; da: 'vuota' | 'testa' }
  | { tipo: 'scena'; scena: string }

/** Quanto fuori dal bordo conta ancora come sopra: copre lo spazio tra i riquadri. */
export const MARGINE_BERSAGLIO = 5
/** Il quarto esterno di un riquadro, a sinistra o a destra, vuol dire «tra questo e il vicino». */
export const FRAZIONE_BORDO = 0.24

/** Il primo bersaglio sotto il puntatore, con un po' di margine; null in mezzo al vuoto. */
export function trovaRilascio(x: number, y: number, bersagli: Bersaglio[], alt: boolean): Rilascio | null {
  const m = MARGINE_BERSAGLIO
  const b = bersagli.find(({ rett: r }) => x >= r.left - m && x <= r.right + m && y >= r.top - m && y <= r.bottom + m)
  if (!b) return null
  switch (b.tipo) {
    case 'suono': {
      const fx = (x - b.rett.left) / (b.rett.right - b.rett.left)
      if (fx < FRAZIONE_BORDO) return { tipo: 'inserisci', riferimento: b.id, prima: true }
      // una copia non scambia niente: al centro si infila dopo il riquadro
      if (fx > 1 - FRAZIONE_BORDO || alt) return { tipo: 'inserisci', riferimento: b.id, prima: false }
      return { tipo: 'scambia', con: b.id }
    }
    case 'vuota':
      return { tipo: 'in-fondo', gruppo: b.gruppo, da: 'vuota' }
    case 'testa':
      return { tipo: 'in-fondo', gruppo: b.gruppo, da: 'testa' }
    case 'scena':
      return { tipo: 'scena', scena: b.id }
  }
}

/** Identifica il gesto: serve a ridisegnare l'anteprima solo quando cambia. */
export const chiaveRilascio = (r: Rilascio | null): string => (r ? JSON.stringify(r) : '')

/** La scritta sotto il riquadro che si trascina. */
export function etichettaGesto(r: Rilascio | null, alt: boolean): string {
  const verbo = alt ? 'Duplica' : 'Sposta'
  if (!r) return alt ? 'Duplica' : ''
  switch (r.tipo) {
    case 'scambia':
      return 'Scambia'
    case 'inserisci':
      return `${verbo} qui`
    case 'in-fondo':
      return r.da === 'vuota' ? `${verbo} in fondo al gruppo` : `${verbo} in «${r.gruppo}»`
    case 'scena':
      return 'Aggiungi alla scena'
  }
}

export type EsitoRilascio = { tavola: Soundboard; id: string; etichetta: string }

const FONDO = Number.MAX_SAFE_INTEGER

/** Dove va il suono: gruppo e posto tra i suoni di quel gruppo (senza di lui, a meno che non sia una copia). */
function destinazione(t: Soundboard, id: string, r: Rilascio, copia: boolean): { gruppo: string; indice: number } | null {
  if (r.tipo === 'in-fondo') return { gruppo: r.gruppo, indice: FONDO }
  if (r.tipo === 'scena') return null
  const rif = t.suoni.find((s) => s.id === (r.tipo === 'scambia' ? r.con : r.riferimento))
  if (!rif) return null
  const vicini = t.suoni.filter((s) => s.gruppo === rif.gruppo && (copia || s.id !== id)).map((s) => s.id)
  const prima = r.tipo === 'inserisci' && r.prima
  return { gruppo: rif.gruppo, indice: vicini.indexOf(rif.id) + (prima ? 0 : 1) }
}

/**
 * Applica un rilascio al suono `id`. `copia` = Alt: il suono resta dov'è e ne nasce una copia (con `idCopia`, se dato).
 * La soundboard di `tavola` è la stessa se non cambia niente. `scena` non è un cambio della soundboard: null.
 */
export function applicaRilascio(
  t: Soundboard,
  id: string,
  r: Rilascio,
  copia: boolean,
  idCopia?: string,
): EsitoRilascio | null {
  if (r.tipo === 'scena') return null
  const mio = t.suoni.find((s) => s.id === id)
  const nessuno = { tavola: t, id, etichetta: '' }
  if (!mio) return nessuno
  const nome = `«${mio.nome}»`
  if (r.tipo === 'scambia' && !copia) {
    const altro = t.suoni.find((s) => s.id === r.con)
    const tavola = scambia(t, id, r.con)
    return altro && tavola !== t ? { tavola, id, etichetta: `Scambia ${nome} e «${altro.nome}»` } : nessuno
  }
  const dove = destinazione(t, id, r, copia)
  if (!dove) return nessuno
  if (copia) {
    const { tavola, id: nuova } = duplica(t, id, idCopia)
    if (!nuova) return nessuno
    return { tavola: sposta(tavola, nuova, dove.gruppo, dove.indice), id: nuova, etichetta: `Duplica ${nome}` }
  }
  // sull'intestazione del proprio gruppo non c'è niente da fare; su una cella vuota, invece, va in fondo
  if (r.tipo === 'in-fondo' && r.da === 'testa' && dove.gruppo === mio.gruppo) return nessuno
  const tavola = sposta(t, id, dove.gruppo, dove.indice)
  if (tavola === t) return nessuno
  return { tavola, id, etichetta: dove.gruppo === mio.gruppo ? `Sposta ${nome}` : `Sposta ${nome} in «${dove.gruppo}»` }
}

/** Alt+Maiusc+frecce: il suono va dove andrebbe la selezione. Nello stesso gruppo scambia, in un altro si infila. */
export function spostaConFrecce(t: Soundboard, id: string, direzione: Direzione, colonne: number): EsitoRilascio | null {
  const mio = t.suoni.find((s) => s.id === id)
  const vicino = mio && suonoVicino(t, id, direzione, colonne)
  const altro = vicino ? t.suoni.find((s) => s.id === vicino) : undefined
  if (!mio || !altro || altro.id === id) return null
  const nome = `«${mio.nome}»`
  if (altro.gruppo === mio.gruppo) return { tavola: scambia(t, id, altro.id), id, etichetta: `Sposta ${nome}` }
  // in un altro gruppo: a sinistra si arriva dopo l'ultimo, nelle altre direzioni davanti al riquadro raggiunto
  const nelGruppo = t.suoni.filter((s) => s.gruppo === altro.gruppo)
  const i = nelGruppo.indexOf(altro) + (direzione === 'sinistra' ? 1 : 0)
  return { tavola: sposta(t, id, altro.gruppo, i), id, etichetta: `Sposta ${nome} in «${altro.gruppo}»` }
}
