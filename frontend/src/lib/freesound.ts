import type { RisultatoFreesound } from '../api'
import { nomeDaFile, tipoDaDurata, type TipoSuono, type Variante } from './soundboard'
import { predefiniti } from './predefiniti'
import { formatMinutiSecondi } from './tempo'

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

/** La data di Freesound (ISO 8601) come «12 mar 2019»; null se manca o non si legge. */
export function formatData(iso: string | null): string | null {
  if (!iso) return null
  const data = new Date(iso)
  if (Number.isNaN(data.getTime())) return null
  return data.toLocaleDateString('it-IT', { day: 'numeric', month: 'short', year: 'numeric' })
}

/** Il file originale in una riga: «WAV, 44,1 kHz, stereo, 712 kB»; mette solo ciò che Freesound dice. */
export function formatFile(r: RisultatoFreesound): string | null {
  const parti = [
    r.tipo_file?.toUpperCase(),
    r.frequenza_hz ? `${(r.frequenza_hz / 1000).toLocaleString('it-IT', { maximumFractionDigits: 1 })} kHz` : null,
    r.canali === 1 ? 'mono' : r.canali === 2 ? 'stereo' : r.canali ? `${r.canali} canali` : null,
    r.peso_b !== null ? formatPeso(r.peso_b) : null,
  ].filter((p): p is string => !!p)
  return parti.length ? parti.join(', ') : null
}

/** Il voto medio come lo legge una persona: «4,6 su 5»; null senza voti. */
export function formatVoto(r: RisultatoFreesound): { voto: string; voti: string | null } | null {
  if (!r.voto_medio) return null
  return {
    voto: `${r.voto_medio.toLocaleString('it-IT', { maximumFractionDigits: 1 })} su 5`,
    voti: r.num_voti ? r.num_voti.toLocaleString('it-IT') : null,
  }
}

const ENTITA: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'", nbsp: ' ' }

/** La descrizione di Freesound può contenere tag HTML: resta il testo, con gli a capo. */
export function testoDescrizione(grezzo: string | null): string {
  return (grezzo ?? '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<[^>]*>/g, '')
    .replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (_, nome: string) => ENTITA[nome])
    .trim()
}

/** Le prime righe di una descrizione lunga; `tagliato` dice se c'è altro da mostrare con «altro». */
export function riassunto(testo: string, aperto: boolean, max = 220): { testo: string; tagliato: boolean } {
  if (testo.length <= max) return { testo, tagliato: false }
  if (aperto) return { testo, tagliato: true }
  const intero = testo.slice(0, max)
  // taglia su una parola intera, se ce n'è una prima del limite
  const spazio = intero.search(/\s\S*$/)
  return { testo: `${(spazio > 0 ? intero.slice(0, spazio) : intero).trimEnd()}…`, tagliato: true }
}

/** Dove va la selezione nella lista dei risultati con un tasto: frecce di un posto, Home e End agli estremi. */
export function spostaSelezione(corrente: number, totale: number, tasto: string): number {
  if (totale === 0) return 0
  const passo = tasto === 'ArrowDown' ? corrente + 1 : tasto === 'ArrowUp' ? corrente - 1 : tasto === 'Home' ? 0 : totale - 1
  return Math.max(0, Math.min(totale - 1, passo))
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

/** Che tipo diventa il suono se lo aggiungi, e perché: il filtro scelto, o la durata contro la soglia. */
export function tipoPrevisto(
  r: RisultatoFreesound,
  filtro: TipoSuono | null,
  soglia_s = predefiniti.valori().soglia_colpo_s,
): { tipo: TipoSuono; nota: string } {
  if (filtro) return { tipo: filtro, nota: 'scelto nel filtro' }
  const tipo = tipoDaDurata(r.durata_s, soglia_s)
  return { tipo, nota: tipo === 'colpo' ? `sotto ${soglia_s} s` : `da ${soglia_s} s in su` }
}

/** La durata di un suono: «0,4 s» per un colpo, «1:04» da dieci secondi in su. */
export function formatDurataSuono(s: number): string {
  const decimi = Math.round(s * 10) / 10
  if (decimi < 10) return `${decimi.toLocaleString('it-IT', { minimumFractionDigits: 1 })} s`
  return formatMinutiSecondi(Math.round(s))
}
