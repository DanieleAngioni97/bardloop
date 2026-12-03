import type { RisultatoFreesound } from '../api'
import { nomeDaFile, tipoDaDurata, type TipoSuono, type Variante } from './soundboard'

export type Ordine = 'score' | 'downloads_desc' | 'rating_desc' | 'duration_asc'

type Durata = { id: string; nome: string; min_s?: number; max_s?: number }

/** Fasce di durata contigue: ogni fascia parte dove finisce la precedente. */
export const DURATE: Durata[] = [
  { id: 'tutte', nome: 'Qualsiasi durata' },
  { id: 'corta', nome: 'Sotto 2 s', max_s: 2 },
  { id: 'breve', nome: 'Da 2 a 10 s', min_s: 2, max_s: 10 },
  { id: 'media', nome: 'Da 10 s a 1 min', min_s: 10, max_s: 60 },
  { id: 'lunga', nome: 'Oltre 1 min', min_s: 60 },
]

export const ORDINI: { id: Ordine; nome: string }[] = [
  { id: 'score', nome: 'Più pertinenti' },
  { id: 'downloads_desc', nome: 'Più scaricati' },
  { id: 'rating_desc', nome: 'Più votati' },
  { id: 'duration_asc', nome: 'Più corti' },
]

/** Il tipo chiede a Freesound i suoni che si ripetono senza stacco (loop) o con un solo evento (colpo). */
export type FiltriFreesound = { tipo: TipoSuono | null; durata: string; ordine: Ordine }

export const FILTRI_VUOTI: FiltriFreesound = { tipo: null, durata: 'tutte', ordine: 'score' }

export function parametriRicerca(q: string, pagina: number, filtri: FiltriFreesound): string {
  const p = new URLSearchParams({ q, pagina: String(pagina) })
  if (filtri.tipo) p.set('tipo', filtri.tipo)
  const durata = DURATE.find((d) => d.id === filtri.durata)
  if (durata?.min_s !== undefined) p.set('min_s', String(durata.min_s))
  if (durata?.max_s !== undefined) p.set('max_s', String(durata.max_s))
  if (filtri.ordine !== 'score') p.set('ordine', filtri.ordine)
  return p.toString()
}

/** Un suono scelto dai risultati, non ancora scaricato: nome, tipo e gruppo si cambiano prima. */
export type VoceSelezione = {
  risultato: RisultatoFreesound
  nome: string
  tipo: TipoSuono
  gruppo: string
  /** perché l'ultimo scaricamento non è riuscito */
  errore?: string
}

export function voceSelezione(r: RisultatoFreesound, tipo: TipoSuono | null, gruppo: string): VoceSelezione {
  return { risultato: r, nome: nomeDaFile(r.nome), tipo: tipo ?? tipoDaDurata(r.durata_s), gruppo }
}

/**
 * Scarica le voci una alla volta (Freesound limita le richieste) e aggiunge subito ogni suono
 * riuscito; una voce fallita non ferma le altre. Restituisce le fallite, ciascuna col suo motivo.
 */
export async function scaricaSelezione<V extends Variante>(
  voci: VoceSelezione[],
  scarica: (id: number) => Promise<V>,
  aggiungi: (v: V, voce: VoceSelezione) => void,
  avanza: (n: number, di: number) => void,
): Promise<VoceSelezione[]> {
  const fallite: VoceSelezione[] = []
  for (const [i, voce] of voci.entries()) {
    avanza(i + 1, voci.length)
    try {
      aggiungi(await scarica(voce.risultato.id), voce)
    } catch (e) {
      fallite.push({ ...voce, errore: (e as Error).message })
    }
  }
  return fallite
}

/** Quanto è arrivato di un originale che il server sta scaricando. */
export type Avanzamento = { arrivati_b: number; attesi_b: number | null }

const MEGA = 1_000_000

/** Il peso come lo legge una persona: «850 kB», «2,4 MB», «12 MB». */
export function formatPeso(byte: number): string {
  if (byte < MEGA) return `${Math.max(1, Math.round(byte / 1000))} kB`
  const mega = byte / MEGA
  return `${mega < 10 ? mega.toLocaleString('it-IT', { maximumFractionDigits: 1 }) : Math.round(mega)} MB`
}

export function testoAvanzamento({ arrivati_b, attesi_b }: Avanzamento): string {
  return attesi_b ? `${formatPeso(arrivati_b)} di ${formatPeso(attesi_b)}` : formatPeso(arrivati_b)
}

/** Il peso della selezione; `tutti` è falso se di qualche suono Freesound non dice il peso. */
export function pesoTotale(voci: VoceSelezione[]): { byte: number; tutti: boolean } {
  return {
    byte: voci.reduce((somma, v) => somma + (v.risultato.peso_b ?? 0), 0),
    tutti: voci.every((v) => v.risultato.peso_b !== null),
  }
}

/**
 * Avvolge `scarica`: mentre il server scarica l'originale, ogni `ogniMs` legge quanto è arrivato e
 * lo passa ad `aggiorna`; alla fine, riuscita o no, `aggiorna` riceve null.
 */
export function conAvanzamento<V>(
  scarica: (id: number) => Promise<V>,
  leggi: (id: number) => Promise<Avanzamento | null>,
  aggiorna: (id: number, a: Avanzamento | null) => void,
  ogniMs = 300,
): (id: number) => Promise<V> {
  return async (id) => {
    let finito = false
    const segui = async () => {
      while (!finito) {
        await new Promise((r) => setTimeout(r, ogniMs))
        if (finito) return
        const a = await leggi(id).catch(() => null)
        if (!finito && a) aggiorna(id, a)
      }
    }
    void segui()
    try {
      return await scarica(id)
    } finally {
      finito = true
      aggiorna(id, null)
    }
  }
}
