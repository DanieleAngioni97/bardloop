import type { OpzioniAudio } from './lib/audio-pd'
import type { Diagnostica } from './lib/diagnostica'
import type { Griglia } from './lib/tempo'
import type { InAttesa } from './lib/attesa'
import type { Ripeti } from './lib/ripeti'
import type { Scheda } from './lib/editor'
import type { Soundboard, Variante, VistaSoundboard } from './lib/soundboard'
import { FILTRI_VUOTI, parametriRicerca, type Avanzamento, type FiltriFreesound } from './lib/freesound'

export type Brano = {
  id: string
  percorso: string
  titolo: string
  artista: string
  album: string
  durata_s: number
  ha_scheda: boolean
  /** Nomi delle sezioni della scheda, in ordine (vuoto senza scheda). */
  sezioni: string[]
  preferito: boolean
  album_id: string
}

/** Un punto da controllare a orecchio, proposto dall'analisi. */
export type Sospetto = { inizio_s: number; fine_s: number; tipo: 'cambio' | 'battiti' | 'battuta' | 'sezione'; nota: string }

export type Analisi = { scheda: Scheda; sospetti: Sospetto[] }

export type RichiestaAnalisi = {
  griglia?: Griglia
  da_s?: number
  a_s?: number
  sezioni?: Scheda['sezioni']
}

export type Album = { id: string; titolo: string; artista: string; copertina: string; brani: string[] }

export type Sezione = {
  indice: number
  nome: string
  pre_s: number
  inizio_s: number
  fine_s: number
  a_fine: 'loop' | 'prosegui'
  vuota: boolean
}

/** Il passaggio a un altro brano, in attesa del caricamento e poi del confine sul brano che suona. */
export type Passaggio = {
  brano: string
  sezione: number | null
  caricato: boolean
  titolo: string
  nome_sezione: string | null
  /** il confine sul brano che suona, come in `InAttesa`; null = subito o alla prossima battuta */
  al_secondo: number | null
}

export type VoceCoda = { id: string; titolo: string; artista: string; durata_s: number }

/** Il clic del metronomo; il volume va da 0 a 1 come quello generale. */
export type Clic = { acceso: boolean; volume: number; suono: 'legno' | 'bip' | 'hihat' }

export type StatoLettore = {
  trasporto: 'fermo' | 'caricamento' | 'suona' | 'pausa'
  modalita: 'plain' | 'adaptive'
  adaptive_attivo: boolean
  brano: Brano | null
  posizione_s: number
  battuta: number | null
  griglia: Griglia | null
  sezioni: Sezione[]
  sezione: number | null
  in_attesa: InAttesa | null
  passaggio: Passaggio | null
  coda: VoceCoda[]
  indice_coda: number
  volume: number
  muto: boolean
  ripeti: Ripeti
  /** Riproduzione casuale: la coda è mescolata, il brano che suona resta primo. */
  casuale: boolean
  clic: Clic
  /** Scelta al volo dalla barra: `brano` = come le schede. */
  dissolvenza: 'brano' | 'netto' | 'dissolvenza'
  motore: { stato: 'attivo' | 'avvio' | 'spento' | 'errore'; messaggio: string | null }
  libreria_pronta: boolean
  errore: string | null
  soundboard: VistaSoundboard
  /** Quante volte è stata salvata la scheda di ogni brano da quando l'app è partita. */
  revisioni_schede: Record<string, number>
}

export type Playlist = { id: string; nome: string; brani: string[] }

export type Cartelle = { libreria: string; cartella_dati: string }

export type Modifica = { quando: string; scheda: string; prima: unknown; dopo: { titolo: string } }

/** Messaggio leggibile dagli errori di FastAPI (testo, o elenco di errori di validazione). */
export function dettaglio(detail: unknown): string | null {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((e: { msg?: string }) => (e.msg ?? '').replace(/^Value error, /, ''))
      .filter(Boolean)
      .join(' ')
  }
  return null
}

async function inviata(percorso: string, init?: RequestInit): Promise<Response> {
  const risposta = await fetch(percorso, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!risposta.ok) {
    const corpo = await risposta.json().catch(() => ({}))
    throw new Error(dettaglio(corpo.detail) ?? risposta.statusText)
  }
  return risposta
}

async function richiesta<T>(percorso: string, init?: RequestInit): Promise<T> {
  return (await inviata(percorso, init)).json() as Promise<T>
}

/** Com'è andato il controllo degli aggiornamenti; senza `controllato` gli altri campi mancano. */
export type InfoAggiornamento = {
  controllato: boolean
  disponibile?: boolean
  versione?: string
  url_pagina?: string
  /** falso se l'app non può aggiornarsi da sola (non impacchettata, cartella non scrivibile…) */
  installabile?: boolean
  /** perché non è installabile, in italiano; vuoto se lo è. Con `non_riuscito`, cosa fare a mano. */
  motivo?: string
  /** l'aggiornamento di prima è partito e non è riuscito: `versione` è quella attesa */
  non_riuscito?: boolean
}

export type FaseAggiornamento = 'fermo' | 'scarica' | 'verifica' | 'installa' | 'riavvio' | 'errore'

/** A che punto è l'installazione; i byte contano solo in `scarica`, il messaggio solo in `errore`. */
export type StatoAggiornamento = { fase: FaseAggiornamento; scaricati: number; totale: number; messaggio: string }

export type StatoFreesound = { configurato: boolean; collegato: boolean }

export type RisultatoFreesound = {
  id: number
  nome: string
  durata_s: number
  autore: string
  tag: string[]
  /** mp3 di alta qualità, ascoltabile senza login */
  anteprima: string
  /** la pagina del suono su Freesound */
  pagina: string
  /** immagine della forma d'onda, se Freesound l'ha calcolata */
  forma_onda: string | null
  /** peso dell'originale, se Freesound lo dice */
  peso_b: number | null
  /** nome leggibile della licenza, es. «CC0» */
  licenza: string | null
  /** formato dell'originale: wav, flac, mp3… */
  tipo_file: string | null
  descrizione: string | null
  /** da 0 a 5 */
  voto_medio: number | null
  num_voti: number | null
  download: number | null
  /** data e ora di creazione su Freesound, ISO 8601 */
  creato: string | null
  frequenza_hz: number | null
  canali: number | null
  /** forma d'onda grande */
  forma_onda_l: string | null
  /** spettrogramma grande */
  spettrogramma_l: string | null
}

export type PaginaFreesound = { totale: number; altri: boolean; risultati: RisultatoFreesound[] }

const json = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

export const api = {
  brani: (q = '') => richiesta<Brano[]>(`/api/brani?q=${encodeURIComponent(q)}`),
  album: () => richiesta<Album[]>('/api/album'),
  preferiti: () => richiesta<string[]>('/api/preferiti'),
  aggiungiPreferito: (id: string) => richiesta<string[]>(`/api/preferiti/${id}`, { method: 'PUT' }),
  togliPreferito: (id: string) => richiesta<string[]>(`/api/preferiti/${id}`, { method: 'DELETE' }),
  scansiona: () => richiesta<{ brani: number }>('/api/libreria/scansiona', { method: 'POST' }),
  lettore: () => richiesta<StatoLettore>('/api/lettore'),
  azione: (azione: string, corpo: unknown = {}) =>
    richiesta<StatoLettore>(`/api/lettore/${azione}`, json(corpo)),
  riavviaMotore: () => richiesta<StatoLettore>('/api/motore/riavvia', { method: 'POST' }),
  registro: () => richiesta<Modifica[]>('/api/registro'),
  cartelle: () => richiesta<Cartelle>('/api/cartelle'),
  playlist: () => richiesta<Playlist[]>('/api/playlist'),
  creaPlaylist: (nome: string, brani: string[] = []) =>
    richiesta<Playlist>('/api/playlist', json({ nome, brani })),
  salvaPlaylist: (p: Playlist) =>
    richiesta<Playlist>(`/api/playlist/${p.id}`, {
      method: 'PUT',
      body: JSON.stringify({ nome: p.nome, brani: p.brani }),
    }),
  eliminaPlaylist: (id: string) => richiesta(`/api/playlist/${id}`, { method: 'DELETE' }),
  scheda: async (id: string): Promise<Scheda | null> => {
    const risposta = await fetch(`/api/schede/${id}`)
    if (risposta.status === 404) return null
    if (!risposta.ok) throw new Error(`scheda non leggibile (${risposta.status})`)
    return risposta.json() as Promise<Scheda>
  },
  nuovaScheda: (id: string) => richiesta<Scheda>(`/api/schede/${id}/nuova`),
  /** La scheda salvata e la revisione che questo salvataggio ha dato al brano (come in `revisioni_schede`). */
  salvaScheda: async (id: string, scheda: Scheda): Promise<{ scheda: Scheda; revisione: number }> => {
    const risposta = await inviata(`/api/schede/${id}`, { method: 'PUT', body: JSON.stringify(scheda) })
    return {
      scheda: (await risposta.json()) as Scheda,
      revisione: Number(risposta.headers.get('X-Revisione-Scheda') ?? 0),
    }
  },
  /** Bozza dell'analisi; con `richiesta` la mappa del tempo riparte dalla griglia della bozza, anche su un tratto. */
  analizza: (id: string, richiestaAnalisi?: RichiestaAnalisi) =>
    richiesta<Analisi>(`/api/schede/${id}/analizza`, richiestaAnalisi ? json(richiestaAnalisi) : { method: 'POST' }),
  copertina: (id: string) => `/api/copertine/${encodeURIComponent(id)}`,
  soundboard: () =>
    richiesta<{ id: string; nome: string; suoni: number; ambientazione: string | null }[]>('/api/soundboard'),
  tavola: (id: string) => richiesta<Soundboard>(`/api/soundboard/${encodeURIComponent(id)}`),
  creaTavola: (nome: string, ambientazione?: string) =>
    richiesta<Soundboard>('/api/soundboard', json({ nome, ambientazione })),
  salvaTavola: (t: Soundboard) =>
    richiesta<Soundboard>(`/api/soundboard/${encodeURIComponent(t.id)}`, { method: 'PUT', body: JSON.stringify(t) }),
  eliminaTavola: (id: string) => richiesta(`/api/soundboard/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  azioneSoundboard: (percorso: string, corpo: unknown = {}) =>
    richiesta<StatoLettore>(`/api/soundboard/${percorso}`, json(corpo)),
  volumeSuono: (tavola: string, suono: string, volume: number) =>
    richiesta<StatoLettore>(
      `/api/soundboard/${encodeURIComponent(tavola)}/suono/${encodeURIComponent(suono)}/volume`,
      { method: 'PUT', body: JSON.stringify({ volume }) },
    ),
  /** Il file va al server così com'è: lo copia tra i suoni e ne misura la durata. */
  importaSuono: (file: File) =>
    richiesta<Variante>(`/api/soundboard/file?nome=${encodeURIComponent(file.name)}`, {
      method: 'POST',
      body: file,
      headers: { 'Content-Type': 'application/octet-stream' },
    }),
  /** L'immagine di un riquadro: il server la copia tra i suoni (png, jpg, webp, fino a 2 MB). */
  importaImmagine: (file: File) =>
    richiesta<{ file: string }>(`/api/soundboard/immagine?nome=${encodeURIComponent(file.name)}`, {
      method: 'POST',
      body: file,
      headers: { 'Content-Type': 'application/octet-stream' },
    }),
  /** Dove leggere un file della cartella dei suoni (anteprima, immagine di un riquadro) */
  fileSoundboard: (nome: string) => `/api/soundboard/file/${encodeURIComponent(nome)}`,
  freesound: () => richiesta<StatoFreesound>('/api/freesound'),
  credenzialiFreesound: (client_id: string, chiave: string) =>
    richiesta<StatoFreesound>('/api/freesound/credenziali', {
      method: 'PUT',
      body: JSON.stringify({ client_id, chiave }),
    }),
  /** Il server apre nel browser la pagina di Freesound dove si autorizza l'app */
  accediFreesound: () => richiesta<{ url: string }>('/api/freesound/accesso', { method: 'POST' }),
  codiceFreesound: (codice: string) => richiesta<StatoFreesound>('/api/freesound/codice', json({ codice })),
  cercaFreesound: (q: string, pagina = 1, filtri: FiltriFreesound = FILTRI_VUOTI) =>
    richiesta<PaginaFreesound>(`/api/freesound/cerca?${parametriRicerca(q, pagina, filtri)}`),
  /** Suoni CC0 vicini a uno dato */
  similiFreesound: (id: number, pagina = 1) =>
    richiesta<PaginaFreesound>(`/api/freesound/suoni/${id}/simili?pagina=${pagina}`),
  /** Scarica il suono tra quelli delle soundboard; risponde come un file importato, con la fonte */
  scaricaFreesound: (id: number) =>
    richiesta<Variante & { anteprima: boolean }>(`/api/freesound/suoni/${id}`, { method: 'POST' }),
  /** Quanto è arrivato dell'originale che il server sta scaricando; null se non lo sta scaricando */
  scaricamentoFreesound: async (id: number): Promise<Avanzamento | null> => {
    const risposta = await fetch(`/api/freesound/suoni/${id}/scaricamento`)
    if (risposta.status === 404) return null
    if (!risposta.ok) throw new Error(`avanzamento non leggibile (${risposta.status})`)
    return risposta.json() as Promise<Avanzamento>
  },
  aggiornamento: () => richiesta<InfoAggiornamento>('/api/aggiornamento'),
  /** Avvia download, verifica e installazione; risponde subito con lo stato. 409 se non si può. */
  installaAggiornamento: () => richiesta<StatoAggiornamento>('/api/aggiornamento/installa', { method: 'POST' }),
  statoAggiornamento: () => richiesta<StatoAggiornamento>('/api/aggiornamento/stato'),
  /** Cosa sta facendo Pd; il server chiede a Pd i dispositivi a ogni richiesta, può volerci qualche secondo */
  diagnostica: () => richiesta<Diagnostica>('/api/diagnostica'),
  /** Le API audio di Pd che questo sistema ha, le frequenze e i valori predefiniti */
  opzioniAudio: () => richiesta<OpzioniAudio>('/api/audio/opzioni'),
  /** `punti`: picchi al secondo, 100 (vista d'insieme) o 1000 (zoom alto) */
  formaOnda: (id: string, punti = 100) =>
    richiesta<{ punti_al_secondo: number; picchi: number[] }>(`/api/brani/${id}/forma-onda?punti=${punti}`),
}
