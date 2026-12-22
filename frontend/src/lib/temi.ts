/**
 * Il registro dei temi selezionabili dalle Impostazioni → Temi.
 *
 * Ogni tema ha il suo file `src/temi/<id>.css` con regole sotto `[data-tema="<id>"]` (token,
 * `color-scheme`, font), che `src/temi-caricati.ts` carica da solo. Le decorazioni stanno sotto
 * `[data-tema="<id>"]:not([data-decorazioni="no"])`. «Base» è il tema di `index.css`, senza file;
 * «Personale» si ricava dai tre colori scelti (colori.ts). Un tema senza file non compare nell'elenco.
 */
import { cssTemaPersonale, derivaTema, type ColoriPersonali } from './colori'
import { PREDEFINITI_DI_FABBRICA } from './predefiniti'

export type IdTema = string
export type Famiglia = (typeof FAMIGLIE)[number]
export type Tema = {
  id: IdTema
  nome: string
  descrizione: string
  famiglia: Famiglia
  chiaro: boolean
  /** fondo, primario, secondario: i pallini della scelta. Se il file del tema li dichiara, valgono quelli */
  anteprima: [string, string, string]
}
export type ScelteTema = { tema: string; decorazioni: boolean; colori_personali: ColoriPersonali }

export const TEMA_DI_FABBRICA: IdTema = 'base'
/** L'ordine in cui le famiglie compaiono nell'elenco. */
export const FAMIGLIE = ['Essenziale', 'Steampunk', 'Fantasy', 'Cyberpunk', 'Altre ambientazioni'] as const

/** Senza un file CSS: Base è `index.css`, Personale è generato dai colori scelti. */
const SENZA_FILE: readonly IdTema[] = ['base', 'personale']

// I colori di anteprima di riserva (valgono finché il file del tema non è letto, vedi anteprimaDaCss)
// sono `--notte`, `--ciano` e `--ambra` del file del tema: temi-anteprima.test.ts li confronta.
export const TEMI: readonly Tema[] = [
  {
    id: 'base',
    nome: 'Base',
    descrizione: 'Notte di città piovosa: indaco scuro, ciano per ciò che suona, ambra per le sezioni.',
    famiglia: 'Essenziale',
    chiaro: false,
    anteprima: ['#12131f', '#4fe3d6', '#f2b33d'],
  },
  {
    id: 'personale',
    nome: 'Personale',
    descrizione: 'Scegli tu fondo, primario e secondario; il resto si ricava, con testi sempre leggibili.',
    famiglia: 'Essenziale',
    chiaro: false,
    anteprima: ['#12131f', '#4fe3d6', '#f2b33d'],
  },
  {
    id: 'ottone',
    nome: 'Ottone',
    descrizione: 'Banco di lavoro in noce di sera: cuoio, ottone brunito e una luce elettrica per ciò che suona.',
    famiglia: 'Steampunk',
    chiaro: false,
    anteprima: ['#1c1713', '#3cc4b8', '#d4a64a'],
  },
  {
    id: 'cianotipo',
    nome: 'Cianotipo',
    descrizione: 'Il progetto di un ingegnere vittoriano: blu di Prussia, linee bianche, ottone.',
    famiglia: 'Steampunk',
    chiaro: false,
    anteprima: ['#0d2540', '#7fdcef', '#e3b65a'],
  },
  {
    id: 'brevetto',
    nome: 'Brevetto',
    descrizione: 'Domanda di brevetto su carta da disegno avorio: inchiostro seppia, blu cianotipo, ottone.',
    famiglia: 'Steampunk',
    chiaro: true,
    anteprima: ['#f5f0e4', '#1d5a86', '#765410'],
  },
  {
    id: 'taverna',
    nome: 'Taverna',
    descrizione: 'Rovere affumicato e pergamena, verde bottiglia per ciò che suona, candela per le sezioni.',
    famiglia: 'Fantasy',
    chiaro: false,
    anteprima: ['#1e1610', '#86d17e', '#ecb04e'],
  },
  {
    id: 'pergamena',
    nome: 'Pergamena',
    descrizione: 'La mappa della campagna sul tavolo: pergamena chiara, inchiostro bruno, verde foresta.',
    famiglia: 'Fantasy',
    chiaro: true,
    anteprima: ['#efe0bc', '#2b6338', '#7a4f04'],
  },
  {
    id: 'bosco',
    nome: 'Bosco',
    descrizione: 'Bosco fatato al crepuscolo: muschio profondo, corteccia, lucciole dorate.',
    famiglia: 'Fantasy',
    chiaro: false,
    anteprima: ['#0f1813', '#d2ec6e', '#baa6ff'],
  },
  {
    id: 'lava',
    nome: 'Lava',
    descrizione: 'La forgia dei nani sotto la montagna: ferro e ossidiana, crepe di lava, rune azzurre.',
    famiglia: 'Fantasy',
    chiaro: false,
    anteprima: ['#0f0e0e', '#ff8b3d', '#8fcdee'],
  },
  {
    id: 'neon',
    nome: 'Neon',
    descrizione: 'Night City sotto la pioggia: blu notte, ciano e magenta al neon.',
    famiglia: 'Cyberpunk',
    chiaro: false,
    anteprima: ['#0a0b1a', '#00f0ff', '#ff2bd6'],
  },
  {
    id: 'militech',
    nome: 'Militech',
    descrizione: 'Equipaggiamento militare: verde oliva scuro, giallo segnaletico, verde salvia.',
    famiglia: 'Cyberpunk',
    chiaro: false,
    anteprima: ['#121410', '#9fc97f', '#f2c230'],
  },
  {
    id: 'afterlife',
    nome: 'Afterlife',
    descrizione: 'Il locale dei mercenari: prugna scura, rosa, ambra e verde acqua.',
    famiglia: 'Cyberpunk',
    chiaro: false,
    anteprima: ['#1c1116', '#ff7aa8', '#ffb547'],
  },
  {
    id: 'manuale',
    nome: 'Manuale',
    descrizione: 'Il manuale di gioco stampato: bianco, nero e rosso, impaginazione netta.',
    famiglia: 'Cyberpunk',
    chiaro: true,
    anteprima: ['#ffffff', '#c0231a', '#7a5200'],
  },
  {
    id: 'roccia',
    nome: 'Roccia',
    descrizione: 'Atlantide: basalto freddo, vene ciano-verdi, oricalco.',
    famiglia: 'Altre ambientazioni',
    chiaro: false,
    anteprima: ['#121616', '#52e5cc', '#d8a961'],
  },
  {
    id: 'frontiera',
    nome: 'Frontiera',
    descrizione: 'Western: cuoio e polvere, arancio al tramonto, salvia del deserto.',
    famiglia: 'Altre ambientazioni',
    chiaro: false,
    anteprima: ['#1d1611', '#e8893f', '#a3c196'],
  },
]

const ID_NOTI = new Set(TEMI.map((t) => t.id))

/** Un id conosciuto resta com'è; qualunque altra cosa (dato vecchio, file modificato) vale «base». */
export function idTemaValido(valore: unknown): IdTema {
  return typeof valore === 'string' && ID_NOTI.has(valore) ? valore : TEMA_DI_FABBRICA
}

/** I temi che si possono scegliere, per famiglia: quelli senza file CSS (ancora) non ci sono. */
export function temiDisponibiliPerFamiglia(conFile: ReadonlySet<string>): { famiglia: Famiglia; temi: Tema[] }[] {
  const disponibile = (t: Tema) => SENZA_FILE.includes(t.id) || conFile.has(t.id)
  return FAMIGLIE.map((famiglia) => ({
    famiglia,
    temi: TEMI.filter((t) => t.famiglia === famiglia && disponibile(t)),
  })).filter((g) => g.temi.length > 0)
}

/** Cosa scrivere sul documento per una scelta: attributi e, per il tema personale, il suo CSS. */
export function statoTema(
  scelte: ScelteTema,
  conFile: ReadonlySet<string>,
): { tema: IdTema; decorazioni: boolean; css: string; avvisi: string[] } {
  const id = idTemaValido(scelte.tema)
  const tema = SENZA_FILE.includes(id) || conFile.has(id) ? id : TEMA_DI_FABBRICA
  if (tema !== 'personale') return { tema, decorazioni: scelte.decorazioni, css: '', avvisi: [] }
  const derivato = derivaTema(scelte.colori_personali)
  return { tema, decorazioni: scelte.decorazioni, css: cssTemaPersonale(derivato), avvisi: derivato.avvisi }
}

/** Ciò che serve di un elemento (il documento) per leggere e scrivere il tema. */
export type RadiceTema = Pick<Element, 'getAttribute' | 'setAttribute' | 'removeAttribute'>

const COLORI_DI_FABBRICA = PREDEFINITI_DI_FABBRICA.colori_personali
const ESADECIMALE = /^#[0-9a-f]{6}$/

/**
 * La scelta che il server ha già scritto sul documento (`data-tema`, `data-decorazioni`, e per il tema
 * personale `data-colori-personali="fondo,primario,secondario"`), per applicarla prima del primo
 * disegno. Null se la pagina non viene dal server (sviluppo con Vite): allora vale la risposta dei predefiniti.
 */
export function scelteIniziali(radice: RadiceTema): ScelteTema | null {
  const tema = radice.getAttribute('data-tema')
  if (tema === null) return null
  const colori = (radice.getAttribute('data-colori-personali') ?? '').split(',')
  const validi = colori.length === 3 && colori.every((c) => ESADECIMALE.test(c))
  return {
    tema,
    decorazioni: radice.getAttribute('data-decorazioni') !== 'no',
    colori_personali: validi
      ? { fondo: colori[0], primario: colori[1], secondario: colori[2] }
      : COLORI_DI_FABBRICA,
  }
}

/**
 * Scrive lo stato del tema sul documento, toccando solo ciò che cambia: un tema già scritto dal
 * server non si toglie e rimette, quindi non c'è un fotogramma con il tema sbagliato.
 */
export function scriviTema(
  radice: RadiceTema,
  stile: { textContent: string | null },
  stato: { tema: IdTema; decorazioni: boolean; css: string },
): void {
  if (radice.getAttribute('data-tema') !== stato.tema) radice.setAttribute('data-tema', stato.tema)
  if (stato.decorazioni) {
    if (radice.getAttribute('data-decorazioni') !== null) radice.removeAttribute('data-decorazioni')
  } else if (radice.getAttribute('data-decorazioni') !== 'no') {
    radice.setAttribute('data-decorazioni', 'no')
  }
  if ((stile.textContent ?? '') !== stato.css) stile.textContent = stato.css
  // il tema è al suo posto: il fondo d'attesa del server (index.html) non serve più
  if (radice.getAttribute('data-tema-in-attesa') !== null) radice.removeAttribute('data-tema-in-attesa')
}

/**
 * I tre colori dei pallini letti dal CSS del tema, se dichiara `--notte`, `--ciano` e `--ambra` in
 * esadecimale nel suo blocco `[data-tema="<id>"] { … }`; altrimenti null e vale il registro.
 */
export function anteprimaDaCss(css: string, id: string): [string, string, string] | null {
  const senzaCommenti = css.replace(/\/\*[\s\S]*?\*\//g, '')
  const blocco = new RegExp(`(?:^|[};])\\s*(?::root)?\\[data-tema=["']${id}["']\\]\\s*\\{([^}]*)\\}`).exec(senzaCommenti)
  if (!blocco) return null
  const token = (nome: string) => new RegExp(`${nome}\\s*:\\s*(#[0-9a-fA-F]{6})\\s*[;}]?`).exec(blocco[1])?.[1].toLowerCase()
  const colori = [token('--notte'), token('--ciano'), token('--ambra')]
  return colori.every((c) => c !== undefined) ? (colori as [string, string, string]) : null
}

// La forma d'onda disegna su canvas con i colori letti dai token: al cambio di tema si ridisegna.
let versione = 0
const ascoltatori = new Set<() => void>()

/** Quante volte è stato applicato un tema: cambia a ogni applicazione (per `useSyncExternalStore`). */
export const versioneTema = (): number => versione

/** Chiede di essere avvisati a ogni tema applicato; restituisce come smettere. */
export function alCambioTema(chiama: () => void): () => void {
  ascoltatori.add(chiama)
  return () => ascoltatori.delete(chiama)
}

/** Da chiamare dopo aver scritto il tema sul documento, quando i token hanno già i valori nuovi. */
export function annunciaTema(): void {
  versione += 1
  ascoltatori.forEach((chiama) => chiama())
}
