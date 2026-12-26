import { predefiniti } from './predefiniti'
import { battitiDi, battutaIn, battutaPiuVicina, fissa, inizioBattuta, togliMarcatore, type Griglia } from './tempo'
import type { Sospetto } from '../api'
import { PRESA_BATTUTA_PX } from './gesti-battuta'

/** La scheda come la salva il backend (docs/architettura.md §5.1). */
export type SezioneScheda = {
  nome: string
  inizio_s: number
  pre_s: number | null
  a_fine: 'loop' | 'prosegui'
  /** Assenti = «come il brano»; devono restare assenti nel JSON salvato. */
  giro_battute?: number
  /** 0 = cambio netto. */
  dissolvenza_ms?: number
}

export type Scheda = {
  versione_formato: number
  file: string
  titolo: string
  durata_s: number
  fine_s: number
  griglia: Griglia | null
  dissolvenze_ms: { salto: number; loop: number }
  /** I cambi aspettano ogni N battute; assente = 1. */
  giro_battute?: number
  sezioni: SezioneScheda[]
  note?: string | null
}

export type SezioneDerivata = {
  indice: number
  nome: string
  pre_s: number
  inizio_s: number
  fine_s: number
  vuota: boolean
}

/** Distanza minima tra due segnaposti, in secondi. */
const DISTANZA = 0.05

const inizioPre = (s: SezioneScheda) => s.pre_s ?? s.inizio_s

const conSezioni = (scheda: Scheda, sezioni: SezioneScheda[]): Scheda => ({ ...scheda, sezioni })

const limita = (x: number, minimo: number, massimo: number) => Math.min(massimo, Math.max(minimo, x))

/** L'inizio di battuta più vicino (R5.3), se l'aggancio è attivo e c'è una griglia. */
export function aggancia(t: number, griglia: Griglia | null, attivo: boolean): number {
  if (!attivo || !griglia || problemiGriglia(griglia).length) return t
  const n = battutaIn(griglia, t)
  const prima = inizioBattuta(griglia, n)
  const dopo = inizioBattuta(griglia, n + 1)
  return Math.max(0, t - prima <= dopo - t ? prima : dopo)
}

/** Col magnete, una battuta trascinata vicino al confine di una sezione (entro la presa del clic) cade
 * esattamente lì: a mano non si centra un confine al millisecondo. */
export function agganciaAiConfini(t: number, confini: readonly number[], pixelAlSecondo: number, attivo: boolean): number {
  if (!attivo || pixelAlSecondo <= 0) return t
  let vicino = t
  let distanza = PRESA_BATTUTA_PX / pixelAlSecondo
  for (const c of confini) {
    if (Math.abs(c - t) <= distanza) {
      vicino = c
      distanza = Math.abs(c - t)
    }
  }
  return vicino
}

/**
 * La griglia della bozza da far seguire al clic: `null` se la bozza non ha griglia,
 * `undefined` se è a metà di una correzione (BPM a zero, battiti non interi) e non va mandata.
 */
export function grigliaPerIlClic(griglia: Griglia | null): Griglia | null | undefined {
  if (!griglia) return null
  return problemiGriglia(griglia).length ? undefined : griglia
}

/** Cosa non va nella griglia, con le regole di domain/sheet.py; vuoto se è valida. */
export function problemiGriglia(griglia: Griglia): string[] {
  const out: string[] = []
  const m = griglia.marcatori
  if (!m.length || m[0].battuta !== 0) out.push('Il primo marcatore di tempo sta sulla battuta 0.')
  if (m.some((x, i) => i > 0 && x.battuta <= m[i - 1].battuta)) out.push('I marcatori di tempo sono fuori ordine.')
  if (!m.every((x) => x.bpm > 0)) out.push('I BPM devono essere più di zero.')
  if (!m.every((x) => Number.isInteger(x.battiti) && x.battiti >= 1 && x.battiti <= 16))
    out.push('I battiti per battuta vanno da 1 a 16.')
  if (griglia.prima_battuta_s < 0) out.push("La prima battuta non può stare prima dell'inizio.")
  return out
}

/** Salto «netto»: la dissolvenza più corta che non fa click (provata nel motore). */
export const SALTO_NETTO_MS = 10

export const saltoNetto = (ms: number) => ms <= SALTO_NETTO_MS

/** Cambi di sezione netti o con dissolvenza; tornando alla dissolvenza riprende `precedente`. */
export function conSalto(
  scheda: Scheda,
  tipo: 'netto' | 'dissolvenza',
  precedente: number,
  // il salto delle schede nuove scelto nelle Impostazioni (1000 ms di fabbrica)
  predefinito = predefiniti.valori().salto_schede_nuove_ms,
): Scheda {
  const salto = tipo === 'netto' ? SALTO_NETTO_MS : saltoNetto(precedente) ? predefinito : precedente
  return { ...scheda, dissolvenze_ms: { ...scheda.dissolvenze_ms, salto } }
}

export type TransizioneSezione = 'brano' | 'netta' | 'dissolvenza'

/** Come entra la sezione: assente = come il brano, 0 = netta, oltre = dissolvenza. */
export const transizioneSezione = (s: SezioneScheda): TransizioneSezione =>
  s.dissolvenza_ms === undefined ? 'brano' : s.dissolvenza_ms === 0 ? 'netta' : 'dissolvenza'

/** I ms da cui parte «dissolvenza» in una sezione: quelli del brano, o il predefinito se il brano è netto. */
export const dissolvenzaDiPartenza = (
  scheda: Scheda,
  predefinito = predefiniti.valori().salto_schede_nuove_ms,
): number => (saltoNetto(scheda.dissolvenze_ms.salto) ? predefinito : scheda.dissolvenze_ms.salto)

/** Il numero intero di un campo, o null se è a metà digitazione (vuoto, decimale) o sotto il minimo:
 * in quel caso il campo resta com'era e la bozza non cambia. */
export function leggiIntero(testo: string, minimo: number): number | null {
  const n = Number(testo)
  return testo.trim() !== '' && Number.isInteger(n) && n >= minimo ? n : null
}

export const impostaGiroBrano = (scheda: Scheda, battute: number): Scheda => ({ ...scheda, giro_battute: battute })

/** Cambia un campo facoltativo della sezione; con `null` lo toglie, così «come il brano» non lascia traccia nel JSON. */
function conCampoSezione(
  scheda: Scheda,
  indice: number,
  campo: 'giro_battute' | 'dissolvenza_ms',
  valore: number | null,
): Scheda {
  const { [campo]: _tolto, ...resto } = scheda.sezioni[indice]
  const nuove = [...scheda.sezioni]
  nuove[indice] = valore === null ? resto : { ...resto, [campo]: valore }
  return conSezioni(scheda, nuove)
}

export const impostaGiroSezione = (scheda: Scheda, indice: number, battute: number | null): Scheda =>
  conCampoSezione(scheda, indice, 'giro_battute', battute)

export const impostaDissolvenzaSezione = (scheda: Scheda, indice: number, ms: number | null): Scheda =>
  conCampoSezione(scheda, indice, 'dissolvenza_ms', ms)

/** La griglia da cui si parte quando l'analisi non ne trova una: 120 BPM in 4/4 dall'inizio. */
export const GRIGLIA_INIZIALE: Griglia = fissa(120, 0, 4)

/** La bozza con la griglia proposta dall'analisi; sezioni, END e dissolvenze restano quelle dell'utente. */
export function conGrigliaProposta(bozza: Scheda, analisi: Scheda): Scheda {
  return { ...bozza, griglia: analisi.griglia ?? GRIGLIA_INIZIALE }
}

/** Vero se la scheda ha sezioni messe dall'utente: più della sola INTRO di una scheda nuova, o
 * quell'INTRO cambiata (nome, inizio, pre-sezione, come finisce, giro o dissolvenza). */
export function haSezioniProprie(scheda: Scheda): boolean {
  if (scheda.sezioni.length !== 1) return scheda.sezioni.length > 1
  const { nome, inizio_s, pre_s, a_fine, giro_battute, dissolvenza_ms } = scheda.sezioni[0]
  const diPartenza =
    nome === 'INTRO' && inizio_s === 0 && pre_s === null && a_fine === 'loop' && giro_battute === undefined && dissolvenza_ms === undefined
  return !diPartenza
}

/** La bozza con griglia e sezioni dell'analisi a cascata, che ha spostato le sezioni dell'utente sulle sue
 * battute: i loro nomi e le loro scelte tornano com'erano. END e dissolvenze restano quelle della bozza. */
export function conAnalisiDelleSezioni(bozza: Scheda, analisi: Scheda): Scheda {
  const stesse = analisi.sezioni.length === bozza.sezioni.length
  return { ...bozza, griglia: analisi.griglia ?? bozza.griglia, sezioni: stesse ? analisi.sezioni : bozza.sezioni }
}

function nomeNuovo(scheda: Scheda): string {
  const usati = new Set(scheda.sezioni.map((s) => s.nome))
  if (!usati.has('NUOVA')) return 'NUOVA'
  let n = 2
  while (usati.has(`NUOVA ${n}`)) n += 1
  return `NUOVA ${n}`
}

/** Nuova sezione in loop all'istante t; nulla se t cade su un segnaposto, in una pre-sezione o oltre la fine. */
export function aggiungiSezione(scheda: Scheda, t: number): Scheda {
  if (t <= 0 || t >= scheda.fine_s) return scheda
  if (scheda.sezioni.some((s) => Math.abs(s.inizio_s - t) < DISTANZA)) return scheda
  const dopo = scheda.sezioni.findIndex((s) => s.inizio_s > t)
  if (dopo >= 0 && inizioPre(scheda.sezioni[dopo]) < t) return scheda
  const nuova: SezioneScheda = { nome: nomeNuovo(scheda), inizio_s: t, pre_s: null, a_fine: 'loop' }
  const sezioni = [...scheda.sezioni]
  sezioni.splice(dopo < 0 ? sezioni.length : dopo, 0, nuova)
  return conSezioni(scheda, sezioni)
}

/** Sposta l'inizio di una sezione (con la sua pre-sezione) restando tra le vicine, oppure END. */
export function spostaSegnaposto(scheda: Scheda, indice: number | 'fine', t: number): Scheda {
  const sezioni = scheda.sezioni
  if (indice === 'fine') {
    const ultima = sezioni[sezioni.length - 1].inizio_s
    return { ...scheda, fine_s: limita(t, ultima + DISTANZA, scheda.durata_s) }
  }
  const s = sezioni[indice]
  const prima = sezioni[indice - 1]
  const dopo = sezioni[indice + 1]
  const minimo = prima ? prima.inizio_s + DISTANZA : 0
  const massimo = (dopo ? inizioPre(dopo) : scheda.fine_s) - DISTANZA
  const inizio = limita(t, minimo, massimo)
  let pre = s.pre_s
  if (pre !== null) {
    pre = Math.max(prima ? inizioPre(prima) : 0, inizio - (s.inizio_s - pre))
    if (pre >= inizio) pre = null
  }
  const nuove = [...sezioni]
  nuove[indice] = { ...s, inizio_s: inizio, pre_s: pre }
  return conSezioni(scheda, nuove)
}

/** Mette (o con null toglie) la pre-sezione; non comincia prima della sezione precedente. */
export function impostaPre(scheda: Scheda, indice: number, t: number | null): Scheda {
  const s = scheda.sezioni[indice]
  const prima = scheda.sezioni[indice - 1]
  const pre = t === null ? null : limita(t, prima ? inizioPre(prima) : 0, s.inizio_s - DISTANZA)
  const nuove = [...scheda.sezioni]
  nuove[indice] = { ...s, pre_s: pre !== null && pre < s.inizio_s ? pre : null }
  return conSezioni(scheda, nuove)
}

export function rinomina(scheda: Scheda, indice: number, nome: string): Scheda {
  const nuove = [...scheda.sezioni]
  nuove[indice] = { ...nuove[indice], nome }
  return conSezioni(scheda, nuove)
}

export function cambiaFine(scheda: Scheda, indice: number, aFine: 'loop' | 'prosegui'): Scheda {
  const nuove = [...scheda.sezioni]
  nuove[indice] = { ...nuove[indice], a_fine: aFine }
  return conSezioni(scheda, nuove)
}

export function eliminaSezione(scheda: Scheda, indice: number): Scheda {
  if (scheda.sezioni.length <= 1) return scheda
  return conSezioni(
    scheda,
    scheda.sezioni.filter((_, i) => i !== indice),
  )
}

/** I, P, F di ogni sezione e i corpi vuoti, come il regista (architettura §4.1, R4.8). */
export function derivaSezioni(scheda: Scheda): SezioneDerivata[] {
  return scheda.sezioni.map((s, i) => {
    const dopo = scheda.sezioni[i + 1]
    const fine = dopo ? inizioPre(dopo) : scheda.fine_s
    return { indice: i, nome: s.nome, pre_s: inizioPre(s), inizio_s: s.inizio_s, fine_s: fine, vuota: fine <= s.inizio_s }
  })
}

/** I problemi che impedirebbero il salvataggio, in italiano (le stesse regole del backend). */
export function errori(scheda: Scheda): string[] {
  const out: string[] = []
  const nomi = new Set<string>()
  if (scheda.giro_battute !== undefined && !(Number.isInteger(scheda.giro_battute) && scheda.giro_battute >= 1))
    out.push('Il giro del brano deve essere un numero intero di battute, da 1 in su.')
  scheda.sezioni.forEach((s, i) => {
    const nome = s.nome.trim()
    if (!nome) out.push('Una sezione non ha nome.')
    else if (nomi.has(nome)) out.push(`Due sezioni si chiamano "${nome}".`)
    else if (nome.toUpperCase() === 'END') out.push('END è la fine del brano: scegli un altro nome.')
    nomi.add(nome)
    if (s.giro_battute !== undefined && !(Number.isInteger(s.giro_battute) && s.giro_battute >= 1))
      out.push(`Il giro di ${nome} deve essere un numero intero di battute, da 1 in su.`)
    if (s.dissolvenza_ms !== undefined && !(Number.isInteger(s.dissolvenza_ms) && s.dissolvenza_ms >= 0))
      out.push(`La dissolvenza di ${nome} deve essere un numero intero di millisecondi, da 0 in su.`)
    const prima = scheda.sezioni[i - 1]
    if (prima && s.inizio_s <= prima.inizio_s) out.push(`${nome} comincia prima di ${prima.nome}.`)
    if (s.pre_s !== null && s.pre_s >= s.inizio_s) out.push(`La pre-sezione di ${nome} deve stare prima del suo inizio.`)
    if (s.pre_s !== null && prima && s.pre_s < inizioPre(prima))
      out.push(`La pre-sezione di ${nome} comincia prima di ${prima.nome}.`)
  })
  const ultima = scheda.sezioni[scheda.sezioni.length - 1]
  if (!scheda.sezioni.length) out.push('Serve almeno una sezione.')
  else if (scheda.fine_s <= ultima.inizio_s || scheda.fine_s > scheda.durata_s)
    out.push('END deve stare dopo l\'ultima sezione e non oltre la fine del brano.')
  if (scheda.griglia) out.push(...problemiGriglia(scheda.griglia))
  return out
}

/** Doppio clic sulla forma d'onda: la testina salta solo se il brano dell'editor è caricato (come Reaper). */
export function saltaAlDoppioClic(
  stato: { brano: { id: string } | null; trasporto: 'fermo' | 'caricamento' | 'suona' | 'pausa' },
  branoId: string,
): boolean {
  return stato.brano?.id === branoId && (stato.trasporto === 'suona' || stato.trasporto === 'pausa')
}

/** Una chiamata a /api/lettore/<azione>, con il suo corpo */
export type ChiamataLettore = { azione: string; corpo?: unknown }

type StatoPlay = { brano: { id: string } | null; trasporto: 'fermo' | 'caricamento' | 'suona' | 'pausa' }

/** Il pulsante Play/Pausa dell'editor: cosa mostra e cosa chiama. */
export type PlayEditor = { mostra: 'play' | 'pausa' | 'carico'; chiamata: ChiamataLettore | null }

/** Un altro brano nel lettore, o nessuno: Play carica quello dell'editor. Sul brano dell'editor
 * Play e Pausa seguono il trasporto vero; in caricamento non c'è niente da chiamare. */
export function playEditor(stato: StatoPlay, branoId: string): PlayEditor {
  if (stato.brano?.id !== branoId) return { mostra: 'play', chiamata: { azione: 'suona-brano', corpo: { id: branoId } } }
  if (stato.trasporto === 'caricamento') return { mostra: 'carico', chiamata: null }
  if (stato.trasporto === 'suona') return { mostra: 'pausa', chiamata: { azione: 'pausa' } }
  return { mostra: 'play', chiamata: { azione: 'play' } }
}

/** Il doppio clic sull'onda: suona il brano dell'editor da `t` in adaptive, qualunque sia il trasporto.
 * Una chiamata sola: il regista sa cosa fare da fermo, in pausa, in caricamento o con un altro brano. */
export function suonaDaPunto(branoId: string, t: number): ChiamataLettore {
  return { azione: 'suona-da', corpo: { id: branoId, secondi: Math.max(0, t) } }
}

const PASSO_MINIMO_S = 0.001

/** Dove va il cursore con le frecce: battuta o battito dopo (+1) o prima (-1); senza griglia
 * un secondo o un decimo. Resta tra 0 e la durata del brano. */
export function passoCursore(
  t: number,
  griglia: Griglia | null,
  direzione: 1 | -1,
  unita: 'battuta' | 'battito',
  durata_s: number,
): number {
  const limitato = (x: number) => Math.min(durata_s, Math.max(0, x))
  if (!griglia) return limitato(t + direzione * (unita === 'battuta' ? 1 : 0.1))
  const n = battutaIn(griglia, t)
  const punti: number[] = []
  for (let k = n - 1; k <= n + 1; k++) {
    const a = inizioBattuta(griglia, k)
    if (unita === 'battuta') {
      punti.push(a)
      continue
    }
    const battiti = battitiDi(griglia, k)
    const battito = (inizioBattuta(griglia, k + 1) - a) / battiti
    for (let j = 0; j < battiti; j++) punti.push(a + j * battito)
  }
  punti.push(inizioBattuta(griglia, n + 2))
  const avanti = punti.filter((p) => p > t + PASSO_MINIMO_S)
  const indietro = punti.filter((p) => p < t - PASSO_MINIMO_S)
  const scelto = direzione === 1 ? Math.min(...avanti) : Math.max(...indietro)
  return limitato(Number.isFinite(scelto) ? scelto : t)
}

/** La sezione prima o dopo quella selezionata, fino a END; senza selezione si parte da un capo. */
export function selezioneVicina(
  selezionata: number | 'fine' | null,
  sezioni: number,
  direzione: 1 | -1,
): number | 'fine' {
  const posizioni: (number | 'fine')[] = [...Array.from({ length: sezioni }, (_, i) => i), 'fine']
  if (selezionata === null) return direzione === 1 ? posizioni[0] : 'fine'
  const i = posizioni.indexOf(selezionata)
  return posizioni[Math.min(posizioni.length - 1, Math.max(0, i + direzione))]
}

/** La sezione della bozza dove sta la testina, per evidenziarla nell'editor: la posizione e non
 * l'indice del regista, che conta le sezioni della scheda salvata. Nessuna da fermo, durante il
 * caricamento o se suona un altro brano. */
export function sezioneCheSuona(
  stato: { brano: { id: string } | null; trasporto: 'fermo' | 'caricamento' | 'suona' | 'pausa'; posizione_s: number },
  branoId: string,
  scheda: Scheda,
): number | 'fine' | null {
  if (!saltaAlDoppioClic(stato, branoId)) return null
  if (stato.posizione_s >= scheda.fine_s) return 'fine'
  let indice = 0
  scheda.sezioni.forEach((s, i) => {
    if (s.inizio_s <= stato.posizione_s) indice = i
  })
  return indice
}

const STESSO_PUNTO_S = 0.01

/** Il punto sospetto dopo (+1) o prima (-1) di t, senza restare su quello dove si è già. */
export function sospettoVicino(sospetti: Sospetto[], t: number, direzione: 1 | -1): Sospetto | null {
  const ordinati = [...sospetti].sort((a, b) => a.inizio_s - b.inizio_s)
  const dopo = ordinati.filter((s) => s.inizio_s > t + STESSO_PUNTO_S)
  const prima = ordinati.filter((s) => s.inizio_s < t - STESSO_PUNTO_S)
  return (direzione === 1 ? dopo[0] : prima[prima.length - 1]) ?? null
}

/** Dopo l'analisi di un tratto: i suoi sospetti nuovi al posto di quelli che c'erano nel
 * tratto; quelli sulle sezioni si rifanno tutti, perché l'analisi li guarda sull'intero brano. */
export function conSospettiDelTratto(vecchi: Sospetto[], nuovi: Sospetto[], da: number, a: number): Sospetto[] {
  const fuori = vecchi.filter((s) => s.tipo !== 'sezione' && (s.fine_s < da || s.inizio_s > a))
  return [...fuori, ...nuovi].sort((x, y) => x.inizio_s - y.inizio_s)
}

/** Quante battute della griglia di adesso stanno nel tratto, contate dalle battute vere (i tempi
 * possono cambiare lungo il tratto): il numero da cui partire per «BPM da due battute» e per la rampa. */
export const battuteNelTratto = (griglia: Griglia, da: number, a: number): number =>
  Math.max(1, battutaPiuVicina(griglia, a) - battutaPiuVicina(griglia, da))

/** Come il registro chiama la rimozione di un marcatore di tempo. */
export const etichettaTolto = (n: number): string => `Tolto il marcatore della battuta ${n}`

/** Il marcatore della battuta n si può togliere: c'è, e non è il primo (dà il tempo dall'inizio). */
export const marcatoreRimovibile = (griglia: Griglia | null, n: number | null): n is number =>
  n !== null && n > 0 && (griglia?.marcatori.some((m) => m.battuta === n) ?? false)

/** La bozza senza il marcatore della battuta n; la stessa bozza se non si può togliere. */
export function senzaMarcatore(bozza: Scheda, n: number): Scheda {
  const griglia = bozza.griglia
  if (!griglia || !marcatoreRimovibile(griglia, n)) return bozza
  return { ...bozza, griglia: togliMarcatore(griglia, n) }
}

/** Cosa toglie Canc o Backspace: il marcatore scelto sulla striscia, se si può togliere; altrimenti
 * la sezione selezionata; se non c'è niente da togliere, null. */
export function bersaglioCanc(
  griglia: Griglia | null,
  marcatoreScelto: number | null,
  selezionata: number | 'fine' | null,
): 'marcatore' | 'sezione' | null {
  if (marcatoreRimovibile(griglia, marcatoreScelto)) return 'marcatore'
  return selezionata === null ? null : 'sezione'
}

export type Tratto = { da: number; a: number }

/** Il tratto tra il cursore e il punto cliccato con Maiuscolo (con aggancio, se attivo); null se coincidono. */
export function trattoTra(cursore: number, t: number, griglia: Griglia | null, agganciaAttivo: boolean): Tratto | null {
  const punto = aggancia(t, griglia, agganciaAttivo)
  if (punto === cursore) return null
  return { da: Math.min(cursore, punto), a: Math.max(cursore, punto) }
}

/** Il tratto da un rombo al successivo (o alla fine del brano) che contiene `t`; null prima del primo. */
export function trattoDelMarcatore(griglia: Griglia, t: number, durata_s: number): Tratto | null {
  const inizi = griglia.marcatori.map((m) => inizioBattuta(griglia, m.battuta))
  const i = inizi.reduce((scelto, inizio, k) => (inizio <= t ? k : scelto), -1)
  if (i < 0) return null
  const a = i + 1 < inizi.length ? inizi[i + 1] : durata_s
  return a > inizi[i] ? { da: inizi[i], a } : null
}

/**
 * Gli estremi del tratto agganciati all'inizio di battuta più vicino (i marcatori stanno su
 * inizi di battuta), se l'aggancio è attivo. Se i due estremi cadrebbero sulla stessa battuta il
 * tratto resta com'è: un tratto vuoto non serve a niente.
 */
export function trattoAgganciato(tratto: Tratto, griglia: Griglia | null, attivo: boolean): Tratto {
  const agganciato = { da: aggancia(tratto.da, griglia, attivo), a: aggancia(tratto.a, griglia, attivo) }
  return agganciato.a - agganciato.da >= TRATTO_MINIMO_S ? agganciato : tratto
}

/** I confini di una sezione: dal suo inizio all'inizio della successiva, o a END. */
export function confiniSezione(scheda: Scheda, indice: number): Tratto {
  const dopo = scheda.sezioni[indice + 1]
  return { da: scheda.sezioni[indice].inizio_s, a: dopo ? dopo.inizio_s : scheda.fine_s }
}

/** Come il registro chiama il ritorno della griglia al punto di partenza. */
export const ETICHETTA_AZZERA_GRIGLIA = 'Griglia azzerata'

/** La bozza con la griglia ripartita da zero: solo il primo marcatore, con il suo tempo e i suoi
 * battiti, sul primo «uno» a 0 s. La stessa bozza se non c'è niente da azzerare. */
export function conGrigliaAzzerata(bozza: Scheda): Scheda {
  const griglia = bozza.griglia
  if (!griglia) return bozza
  const primo = griglia.marcatori[0]
  if (griglia.prima_battuta_s === 0 && griglia.marcatori.length === 1 && !primo.graduale) return bozza
  return { ...bozza, griglia: { prima_battuta_s: 0, marcatori: [{ ...primo, graduale: false }] } }
}

/** Distanza minima tra inizio e fine di un tratto, in secondi. */
export const TRATTO_MINIMO_S = 0.01

/** Il tratto con un estremo cambiato a numero; lo stesso tratto se il valore non sta nel brano o li scambia. */
export function conConfineTratto(tratto: Tratto, estremo: 'da' | 'a', valore: number, durata_s: number): Tratto {
  if (!Number.isFinite(valore) || valore < 0 || valore > durata_s) return tratto
  const nuovo = { ...tratto, [estremo]: valore }
  // 1e-9 s di tolleranza: in virgola mobile 10.01 - 10 vale 0.00999…, ma è la distanza minima ammessa
  return nuovo.a - nuovo.da >= TRATTO_MINIMO_S - 1e-9 ? nuovo : tratto
}
