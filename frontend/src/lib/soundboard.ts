/** Dati della soundboard e regole che restano nel browser: tasti, ordine della griglia, tipo dalla durata. */
import { tastiDelLettore } from './collisioni-scorciatoie'
import { predefiniti } from './predefiniti'

/** loop: suona di continuo · colpo: una volta a ogni pressione · sparso: torna a intervalli casuali */
export type TipoSuono = 'loop' | 'colpo' | 'sparso'

export const NOME_TIPO: Record<TipoSuono, string> = { loop: 'Loop', colpo: 'Colpo', sparso: 'Sparso' }

/** Un id nuovo per suoni, scene e soundboard. */
export const nuovoId = (prefisso: string) => `${prefisso}-${crypto.randomUUID().slice(0, 8)}`

/** Da dove viene un suono scaricato (Freesound): chi l'ha registrato, la sua pagina, la licenza */
export type Fonte = { autore: string; pagina: string; licenza: string }

export type Variante = { file: string; durata_s: number; fonte?: Fonte }

export type Suono = {
  id: string
  nome: string
  tipo: TipoSuono
  gruppo: string
  varianti: Variante[]
  volume: number
  dissolvenza_ms: number
  /** Solo per i suoni sparsi: attesa minima e massima tra due ripetizioni */
  intervallo_s?: [number, number]
  /** Aspetto del riquadro: id di un'icona del set incluso (lib/icone-suoni) */
  icona?: string | null
  /** Chiave della tavolozza (COLORI_SUONO) */
  colore?: string | null
  /** Un file png, jpg o webp tra i suoni; prende il posto dell'icona */
  immagine?: string | null
  /** Il tasto che lo suona (schema 2): unico nella soundboard, lo segue quando si sposta; null = nessuno */
  tasto?: string | null
}

/** Una scena: quali suoni sono accesi e a che volume */
export type Scena = { id: string; nome: string; suoni: Record<string, number> }

export type Soundboard = {
  id: string
  nome: string
  /** Raggruppa le soundboard nella loro pagina (Fantasy, Steampunk…); null = «Altre» */
  ambientazione: string | null
  gruppi: string[]
  suoni: Suono[]
  scene: Scena[]
  /** La musica si abbassa mentre suona un colpo */
  ducking: boolean
}

export type Colpo = { suono: string; variante: number; inizio_ms: number; fine_ms: number }

/** Quello che suona ora, nella forma dei riquadri. Lo decide il server (regista della soundboard). */
export type StatoSoundboard = {
  accesi: string[]
  colpi: Colpo[]
  volumi: Record<string, number>
  scena: string | null
}

export const STATO_VUOTO: StatoSoundboard = { accesi: [], colpi: [], volumi: {}, scena: null }

/** Stato di un file: caricato nel motore, in arrivo, oppure mancante o illeggibile. */
export type StatoFile = 'attesa' | 'caricamento' | 'pronto' | 'errore'

/** La chiave `soundboard` di /api/lettore (docs/ux/soundboard/specifica.md §4.3). Tempi in ms dall'epoca. */
export type VistaSoundboard = {
  attiva: string | null
  accesi: string[]
  colpi: { suono: string; variante: number; inizio_ms: number; durata_ms: number }[]
  scena: string | null
  volume: number
  volumi: Record<string, number>
  musica_abbassata: boolean
  sfuma_fino_ms: number
  file: Record<string, StatoFile>
}

export function daVista(vista: VistaSoundboard | undefined): StatoSoundboard {
  if (!vista) return STATO_VUOTO
  return {
    accesi: vista.accesi,
    colpi: vista.colpi.map((c) => ({
      suono: c.suono,
      variante: c.variante,
      inizio_ms: c.inizio_ms,
      fine_ms: c.inizio_ms + c.durata_ms,
    })),
    volumi: vista.volumi,
    scena: vista.scena,
  }
}

/** I suoni come appaiono nella griglia: gruppo dopo gruppo. */
export const suoniInOrdine = (tavola: Soundboard): Suono[] =>
  tavola.gruppi.flatMap((g) => tavola.suoni.filter((s) => s.gruppo === g))

const RIGHE_TASTIERA = ['1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm']

/** I tasti dei riquadri, riga per riga: senza quelli del lettore (S, N, M), che sulla pagina farebbero due cose. */
export const TASTI_RIQUADRI = RIGHE_TASTIERA.join('')
  .split('')
  .filter((t) => !tastiDelLettore().has(t))

/** Il tasto di ogni suono viene dalla sua posizione nella griglia, riga per riga come sulla tastiera. */
export function tastiPerSuoni(suoni: Suono[]): Map<string, string> {
  return new Map(suoni.slice(0, TASTI_RIQUADRI.length).map((s, i) => [s.id, TASTI_RIQUADRI[i]]))
}

/** Sotto la soglia delle Impostazioni (10 s di fabbrica) un suono è un colpo, sopra un loop. */
export const tipoDaDurata = (durata_s: number, soglia_s = predefiniti.valori().soglia_colpo_s): TipoSuono =>
  durata_s < soglia_s ? 'colpo' : 'loop'

/** Se un suono può suonare: basta una variante caricata; manca se tutte sono in errore. */
export function disponibilita(suono: Suono, file: Record<string, StatoFile>): 'pronto' | 'caricamento' | 'errore' {
  const stati = suono.varianti.map((v) => file[v.file])
  if (stati.includes('pronto')) return 'pronto'
  if (stati.length > 0 && stati.every((s) => s === 'errore')) return 'errore'
  return 'caricamento'
}

/** Attesa minima e massima di un suono sparso appena creato, in secondi. */
export const INTERVALLO_SPARSO: [number, number] = [10, 30]

export const nomeDaFile = (file: string) => {
  const base = file.replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' ').trim()
  return base.charAt(0).toUpperCase() + base.slice(1)
}

/** Un suono nuovo da un file importato o scaricato; senza tipo scelto, lo decide la durata. */
export function suonoDaVariante(v: Variante, gruppo: string, tipo: TipoSuono = tipoDaDurata(v.durata_s)): Suono {
  return {
    id: nuovoId('suono'),
    nome: nomeDaFile(v.file),
    tipo,
    gruppo,
    varianti: [v],
    volume: 0.8,
    dissolvenza_ms: tipo === 'colpo' ? 0 : 2000,
    ...(tipo === 'sparso' ? { intervallo_s: INTERVALLO_SPARSO } : {}),
  }
}
