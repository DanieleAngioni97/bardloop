/**
 * L'ordinamento per colonna dell'elenco dei brani, senza interfaccia. Il clic su un'intestazione passa da
 * crescente a decrescente a "ordine naturale" (quello della playlist o della libreria).
 */
import type { Brano } from '../api'

export type Colonna = 'titolo' | 'artista' | 'album' | 'durata'
export type Direzione = 'asc' | 'desc'
export type Ordinamento = { colonna: Colonna; direzione: Direzione }

const COLONNE: Colonna[] = ['titolo', 'artista', 'album', 'durata']
const DIREZIONI: Direzione[] = ['asc', 'desc']

/** Italiano, senza distinguere maiuscole e accenti; "Traccia 9" viene prima di "Traccia 10". */
const confronto = new Intl.Collator('it', { sensitivity: 'base', numeric: true })

/** Cosa succede al clic su un'intestazione: un'altra colonna parte crescente. */
export function prossimoOrdinamento(corrente: Ordinamento | null, colonna: Colonna): Ordinamento | null {
  if (corrente?.colonna !== colonna) return { colonna, direzione: 'asc' }
  return corrente.direzione === 'asc' ? { colonna, direzione: 'desc' } : null
}

/** Le posizioni dei brani nell'ordine richiesto; a parità resta l'ordine naturale (anche in senso decrescente). */
export function ordineIndici(brani: Brano[], ordinamento: Ordinamento | null): number[] {
  const indici = brani.map((_, i) => i)
  if (!ordinamento) return indici
  const { colonna, direzione } = ordinamento
  const verso = direzione === 'asc' ? 1 : -1
  const chiave = (b: Brano) => (colonna === 'durata' ? b.durata_s : b[colonna])
  return indici.sort((i, j) => {
    const a = chiave(brani[i])
    const b = chiave(brani[j])
    const c = typeof a === 'number' && typeof b === 'number' ? a - b : confronto.compare(String(a), String(b))
    return c * verso || i - j
  })
}

function tutti(testo: string | null): Record<string, unknown> {
  try {
    const dati: unknown = JSON.parse(testo ?? '{}')
    return dati && typeof dati === 'object' && !Array.isArray(dati) ? (dati as Record<string, unknown>) : {}
  } catch {
    return {}
  }
}

/** L'ordinamento ricordato per una vista, da testo salvato nelle preferenze; null se manca o è illeggibile. */
export function ordinamentoDi(testo: string | null, vista: string): Ordinamento | null {
  const o = tutti(testo)[vista] as Partial<Ordinamento> | null | undefined
  if (!o || !COLONNE.includes(o.colonna as Colonna) || !DIREZIONI.includes(o.direzione as Direzione)) return null
  return { colonna: o.colonna as Colonna, direzione: o.direzione as Direzione }
}

/** Il testo da salvare dopo aver cambiato l'ordinamento di una vista (le altre viste restano come sono). */
export function testoConOrdinamento(testo: string | null, vista: string, ordinamento: Ordinamento | null): string {
  const dati = tutti(testo)
  if (ordinamento) dati[vista] = ordinamento
  else delete dati[vista]
  return JSON.stringify(dati)
}
