/**
 * Un marcatore di tempo, come in Reaper: dalla battuta `battuta` (contata dalla prima, che è la 0)
 * le battute hanno `battiti` battiti a `bpm`. Con `graduale` il tempo va per gradi fino al marcatore dopo.
 */
export type Marcatore = { battuta: number; bpm: number; battiti: number; graduale: boolean }

/** La mappa del tempo (formato 2 delle schede): il primo marcatore sta sulla battuta 0. */
export type Griglia = {
  prima_battuta_s: number
  marcatori: Marcatore[]
}

/** Una griglia a tempo fisso: un solo marcatore. */
export const fissa = (bpm: number, prima_battuta_s: number, battiti: number): Griglia => ({
  prima_battuta_s,
  marcatori: [{ battuta: 0, bpm, battiti, graduale: false }],
})

const durataBattuta = (m: Marcatore) => (m.battiti * 60) / m.bpm

/** Un tratto a battute uguali, come `segments` di domain/grid.py; `fine` null per l'ultimo. */
export type Tratto = { da: number; inizio: number; durata: number; fine: number | null; battiti: number }

/**
 * Secondi dall'inizio di una rampa di `battiti` battiti (lineare in BPM rispetto al tempo, come
 * in Reaper) al battito `battito`; la stessa formula di `ramp_offset_s` in domain/grid.py.
 */
function scartoInRampa(da: number, a: number, battiti: number, battito: number): number {
  const durata = (120 * battiti) / (da + a)
  const k = (a - da) / durata
  return (120 * battito) / (da + Math.sqrt(da * da + 120 * k * battito))
}

/** I tratti a battute uguali: uno per marcatore fisso, uno per battuta in una rampa. */
export function tratti(g: Griglia): Tratto[] {
  const out: Tratto[] = []
  let inizio = g.prima_battuta_s
  g.marcatori.forEach((m, i) => {
    const dopo = g.marcatori[i + 1]
    if (!dopo || !m.graduale) {
      const durata = durataBattuta(m)
      out.push({ da: m.battuta, inizio, durata, fine: dopo?.battuta ?? null, battiti: m.battiti })
      if (dopo) inizio += (dopo.battuta - m.battuta) * durata
      return
    }
    const battute = dopo.battuta - m.battuta
    const scarti = Array.from({ length: battute + 1 }, (_, j) =>
      scartoInRampa(m.bpm, dopo.bpm, battute * m.battiti, j * m.battiti),
    )
    for (let j = 0; j < battute; j++) {
      const da = m.battuta + j
      out.push({ da, inizio: inizio + scarti[j], durata: scarti[j + 1] - scarti[j], fine: da + 1, battiti: m.battiti })
    }
    inizio += scarti[battute]
  })
  return out
}

const ultimoCon = <T,>(elenco: T[], vale: (x: T) => boolean): T =>
  elenco.reduce((scelto, x) => (vale(x) ? x : scelto), elenco[0])

const trattoDi = (g: Griglia, n: number) => ultimoCon(tratti(g), (x) => x.da <= n)

/** Dove comincia la battuta n (negativa prima della prima). */
export function inizioBattuta(g: Griglia, n: number): number {
  const t = trattoDi(g, n)
  return t.inizio + (n - t.da) * t.durata
}

/** Quanti battiti ha la battuta n. */
export const battitiDi = (g: Griglia, n: number): number => trattoDi(g, n).battiti

/** Dove cade il battito k (da 0) della battuta n. */
const battitoDi = (g: Griglia, n: number, k: number): number => {
  const inizio = inizioBattuta(g, n)
  return inizio + (k * (inizioBattuta(g, n + 1) - inizio)) / battitiDi(g, n)
}

/** Secondi in "m:ss", come il tempo trascorso dei lettori musicali. */
export function formatMinutiSecondi(secondi: number): string {
  const totale = Number.isFinite(secondi) && secondi > 0 ? Math.floor(secondi) : 0
  const minuti = Math.floor(totale / 60)
  const resto = totale % 60
  return `${minuti}:${String(resto).padStart(2, '0')}`
}

/** Le schede salvano i tempi al millesimo: un inizio può cadere un soffio prima del confine. */
const TOLLERANZA_S = 0.005

/** La battuta in cui cade t (negativa prima della prima battuta). */
export function battutaIn(g: Griglia, t: number): number {
  const tr = ultimoCon(tratti(g), (x) => x.inizio <= t + TOLLERANZA_S)
  const n = tr.da + Math.floor((t - tr.inizio + TOLLERANZA_S) / tr.durata)
  return tr.fine === null ? n : Math.min(n, tr.fine - 1)
}

/** Quanto dura la battuta in cui cade t. */
export function lunghezzaBattuta(g: Griglia, t: number): number {
  const n = battutaIn(g, t)
  return inizioBattuta(g, n + 1) - inizioBattuta(g, n)
}

/** Secondi in "battuta.battito" (R2.2); le battute si contano da 0, come nelle schede. */
export function formatBattute(secondi: number, griglia: Griglia | null): string {
  if (!griglia) return formatMinutiSecondi(secondi)
  const n = battutaIn(griglia, secondi)
  const inizio = inizioBattuta(griglia, n)
  const battiti = battitiDi(griglia, n)
  const battito = battitoDi(griglia, n, 1) - inizio
  const b = Math.min(battiti, Math.floor((secondi - inizio + TOLLERANZA_S) / battito) + 1)
  return `${n}.${b}`
}

export type SegnoRighello = { t: number; tipo: 'battuta' | 'battito'; numero: number | null }

/** Spazio minimo, in pixel, per un battito e per il numero di una battuta. */
const BATTITO_MINIMO_PX = 6
const NUMERO_MINIMO_PX = 32

/**
 * I segni del righello, come in Reaper: ogni battuta con il suo numero (contato come in formatBattute)
 * e ogni battito. Se lo zoom è basso spariscono i battiti e si numera una battuta ogni 2, 4, 8…
 */
export function segniRighello(griglia: Griglia, durata_s: number, pixelAlSecondo: number): SegnoRighello[] {
  const elenco = tratti(griglia)
  if (!elenco.every((t) => t.durata > 0)) return []
  const corta = Math.min(...elenco.map((t) => t.durata))
  let passo = 1
  while (corta * passo * pixelAlSecondo < NUMERO_MINIMO_PX) passo *= 2
  const conBattiti = Math.min(...elenco.map((t) => t.durata / t.battiti)) * pixelAlSecondo >= BATTITO_MINIMO_PX
  const segni: SegnoRighello[] = []
  for (let n = battutaIn(griglia, 0); inizioBattuta(griglia, n) < durata_s; n++) {
    const inizio = inizioBattuta(griglia, n)
    if (inizio >= 0) segni.push({ t: inizio, tipo: 'battuta', numero: n >= 0 && n % passo === 0 ? n : null })
    if (!conBattiti) continue
    for (let k = 1; k < battitiDi(griglia, n); k++) {
      const t = battitoDi(griglia, n, k)
      if (t >= 0 && t < durata_s) segni.push({ t, tipo: 'battito', numero: null })
    }
  }
  return segni.sort((a, b) => a.t - b.t)
}

const decimillesimi = (x: number) => Math.round(x * 1e4) / 1e4

/**
 * La griglia spostata in avanti (secondi > 0) o indietro. Prima di 0 si passa alla battuta dopo:
 * le battute si rinumerano e i marcatori restano sulle loro battute.
 */
export function spostaGriglia(griglia: Griglia, secondi: number): Griglia {
  const battuta = tratti(griglia)[0].durata
  const prima = griglia.prima_battuta_s + secondi
  const saltate = prima < 0 ? Math.ceil(-prima / battuta - 1e-9) : 0
  const marcatori = griglia.marcatori
    .map((m, i) => (i === 0 ? m : { ...m, battuta: m.battuta - saltate }))
    .filter((m, i) => i === 0 || m.battuta > 0)
  return { prima_battuta_s: decimillesimi(prima + saltate * battuta), marcatori }
}

/** Sposta la griglia di `battiti` movimenti del primo marcatore: un brano in levare di due si corregge con +2. */
export const spostaDiBattiti = (griglia: Griglia, battiti: number): Griglia =>
  spostaGriglia(griglia, (battiti * 60) / griglia.marcatori[0].bpm)

/**
 * «L'uno è qui»: il battito più vicino a `t` diventa il primo della battuta. Tra le battute
 * possibili si tiene la più vicina alla prima di prima, così la numerazione non salta.
 */
export function unoQui(griglia: Griglia, t: number): Griglia {
  const n = battutaIn(griglia, t)
  const inizio = inizioBattuta(griglia, n)
  const battito = battitoDi(griglia, n, 1) - inizio
  const uno = inizio + Math.round((t - inizio) / battito) * battito
  // la battuta più vicina al nuovo «uno» si sposta lì, e con lei tutta la griglia
  const vicina = [n - 1, n, n + 1].reduce((a, b) =>
    Math.abs(inizioBattuta(griglia, b) - uno) < Math.abs(inizioBattuta(griglia, a) - uno) ? b : a,
  )
  return spostaGriglia(griglia, uno - inizioBattuta(griglia, vicina))
}

/** Spazio minimo tra due battute che si spostano, in secondi. */
const BATTUTA_MINIMA_S = 0.05

/** Sotto questo spostamento (un decimillesimo, la precisione della griglia) una battuta non si è mossa. */
const NESSUNO_SPOSTAMENTO_S = 1e-4

/** La griglia con i marcatori dati, in ordine, senza doppioni (vince l'ultimo per battuta). */
function conMarcatori(g: Griglia, marcatori: Marcatore[]): Griglia {
  const perBattuta = new Map(marcatori.filter((m) => m.battuta >= 0).map((m) => [m.battuta, m]))
  return { ...g, marcatori: [...perBattuta.values()].sort((a, b) => a.battuta - b.battuta) }
}

/** Il marcatore che fa durare la battuta n `durata` secondi, con i battiti che ha già. */
const conDurata = (g: Griglia, n: number, durata: number): Marcatore => {
  const battiti = battitiDi(g, n)
  return { battuta: n, bpm: (battiti * 60) / durata, battiti, graduale: false }
}

/** Un marcatore sulla battuta n con il tempo che c'è già lì: le battute dopo non si muovono. */
const tempoDi = (g: Griglia, n: number): Marcatore =>
  g.marcatori.find((m) => m.battuta === n) ?? conDurata(g, n, trattoDi(g, n).durata)

/**
 * Sposta la battuta n a t. A cascata (`sola` falso) si spostano anche tutte le successive e le
 * precedenti restano ferme; con `sola` si sposta solo lei e le due vicine cambiano durata.
 * Come in Reaper: lo spostamento cambia il tempo dei marcatori sulle battute vicine.
 */
export function spostaBattuta(g: Griglia, n: number, t: number, sola: boolean): Griglia {
  if (n <= 0 && !sola) return Math.abs(t - g.prima_battuta_s) < NESSUNO_SPOSTAMENTO_S ? g : spostaGriglia(g, t - g.prima_battuta_s)
  const prima = n > 0 ? inizioBattuta(g, n - 1) : null
  const dopo = inizioBattuta(g, n + 1)
  const minimo = prima !== null ? prima + BATTUTA_MINIMA_S : 0
  const massimo = sola ? dopo - BATTUTA_MINIMA_S : Infinity
  const nuovo = Math.min(massimo, Math.max(minimo, t))
  // uno spostamento nullo non scrive marcatori: un clic sulla linea non deve cambiare la griglia
  if (Math.abs(nuovo - inizioBattuta(g, n)) < NESSUNO_SPOSTAMENTO_S) return g
  // la precedente si allunga o si accorcia fino al nuovo inizio
  const precedente = prima !== null ? [conDurata(g, n - 1, nuovo - prima)] : []
  const base = n === 0 ? { ...g, prima_battuta_s: decimillesimi(nuovo) } : g
  if (!sola) return conMarcatori(base, [...g.marcatori, ...precedente, tempoDi(g, n)])
  // da sola: lei finisce dove cominciava la successiva, e da lì il tempo resta quello di prima
  return conMarcatori(base, [...g.marcatori, ...precedente, conDurata(g, n, dopo - nuovo), tempoDi(g, n + 1)])
}

/** Il BPM di un marcatore da stirare, come per una rampa: fuori da qui il trascinamento si ferma. */
const BPM_STIRATO_MIN = 20
const BPM_STIRATO_MAX = 400

/**
 * Trascinare il rombo della battuta n a t, come in Reaper: il tratto dal marcatore prima fino a n si
 * stira in modo uniforme (il marcatore prima cambia BPM, le battute in mezzo si muovono insieme) e
 * dalla n in poi ogni battuta tiene la sua durata. Se il marcatore prima è `graduale` resta una rampa:
 * cambia il suo BPM di partenza, con la formula di `conRampa` (durata = 120·battiti / (bpm_da + bpm_a)).
 * Il BPM risultante sta tra 20 e 400: oltre, il rombo si ferma al limite. La battuta 0 sposta tutta la griglia.
 */
export function stiraFinoA(g: Griglia, n: number, t: number): Griglia {
  if (n <= 0) return spostaBattuta(g, n, t, false)
  // un marcatore sulla n con il tempo che c'è già: le battute da lì in poi tengono la loro durata
  const con = aggiungiMarcatore(g, n)
  const prima = ultimoCon(con.marcatori, (m) => m.battuta < n)
  const arrivo = con.marcatori.find((m) => m.battuta === n)!
  const partenza = inizioBattuta(con, prima.battuta)
  const battiti = (n - prima.battuta) * prima.battiti
  // somma dei BPM per la durata del tratto: 120·battiti / durata; fisso = 2·bpm, graduale = bpm_da + bpm_a
  const k = prima.graduale ? 120 * battiti : 60 * battiti
  const fuori = prima.graduale ? arrivo.bpm : 0
  const durata = Math.min(k / (BPM_STIRATO_MIN + fuori), Math.max(k / (BPM_STIRATO_MAX + fuori), t - partenza))
  // uno spostamento nullo non scrive niente: un clic sul rombo non deve cambiare la griglia
  if (Math.abs(partenza + durata - inizioBattuta(con, n)) < NESSUNO_SPOSTAMENTO_S) return g
  const bpm = k / durata - fuori
  return conMarcatori(con, [...con.marcatori, { ...prima, bpm }])
}

/** Toglie il marcatore della battuta n: continua il tempo del marcatore prima. Il primo resta. */
export const togliMarcatore = (g: Griglia, n: number): Griglia =>
  n <= 0 ? g : { ...g, marcatori: g.marcatori.filter((m) => m.battuta !== n) }

/** Il marcatore in vigore sulla battuta n. */
export const marcatoreDi = (g: Griglia, n: number): Marcatore => ultimoCon(g.marcatori, (m) => m.battuta <= n)

/** Il BPM che c'è all'inizio della battuta n: in una rampa, quello di quel punto della rampa. */
function bpmAllaBattuta(g: Griglia, n: number): number {
  const m = marcatoreDi(g, n)
  const dopo = g.marcatori.find((x) => x.battuta > m.battuta)
  if (!m.graduale || !dopo) return m.bpm
  const durata = inizioBattuta(g, dopo.battuta) - inizioBattuta(g, m.battuta)
  return m.bpm + ((dopo.bpm - m.bpm) * (inizioBattuta(g, n) - inizioBattuta(g, m.battuta))) / durata
}

/** Un marcatore sulla battuta n con il tempo che c'è già: nessuna battuta si sposta. In una
 * rampa la divide in due rampe che passano per lo stesso punto. */
export function aggiungiMarcatore(g: Griglia, n: number): Griglia {
  if (n <= 0 || g.marcatori.some((m) => m.battuta === n)) return g
  const m = marcatoreDi(g, n)
  const graduale = m.graduale && g.marcatori.some((x) => x.battuta > n)
  return conMarcatori(g, [...g.marcatori, { ...m, battuta: n, bpm: bpmAllaBattuta(g, n), graduale }])
}

/** Cambia BPM, battiti o graduale del marcatore della battuta n. */
export const cambiaMarcatore = (
  g: Griglia,
  n: number,
  campi: Partial<Pick<Marcatore, 'bpm' | 'battiti' | 'graduale'>>,
): Griglia => ({ ...g, marcatori: g.marcatori.map((m) => (m.battuta === n ? { ...m, ...campi } : m)) })

/** ×2: il doppio del tempo con gli stessi battiti. Le battute si dimezzano e si contano il
 * doppio, la musica resta dov'è (un battito preso a metà velocità dall'analisi). */
export const raddoppia = (g: Griglia): Griglia => ({
  ...g,
  marcatori: g.marcatori.map((m) => ({ ...m, battuta: m.battuta * 2, bpm: m.bpm * 2 })),
})

/** ÷2: metà del tempo, battute lunghe il doppio; un marcatore su una battuta dispari va su quella prima. */
export const dimezza = (g: Griglia): Griglia =>
  conMarcatori(
    g,
    g.marcatori.map((m) => ({ ...m, battuta: Math.floor(m.battuta / 2), bpm: m.bpm / 2 })),
  )

/** La battuta il cui inizio è più vicino a t. */
export function battutaPiuVicina(g: Griglia, t: number): number {
  const vicina = battutaIn(g, t)
  return t - inizioBattuta(g, vicina) <= inizioBattuta(g, vicina + 1) - t ? vicina : vicina + 1
}

/**
 * BPM da due battute (Q8): la battuta più vicina ad `a` va ad `a`, e `battute` battute dopo cade
 * a `b`. In mezzo un solo tempo; dopo, le battute tengono la durata che avevano.
 */
export function daDueBattute(g: Griglia, a: number, b: number, battute: number): Griglia {
  const n = battutaPiuVicina(g, a)
  const ferma = spostaBattuta(g, n, a, false)
  const fine = n + battute
  const dopo = tempoDi(ferma, fine)
  const fuori = ferma.marcatori.filter((m) => m.battuta < n || m.battuta > fine)
  return conMarcatori(ferma, [...fuori, conDurata(ferma, n, (b - a) / battute), dopo])
}

/** La griglia con la rampa fatta, oppure perché non si può fare (in italiano, per chi usa l'editor). */
export type EsitoRampa = { griglia: Griglia } | { errore: string }

/** Il BPM di partenza di una rampa deve stare qui in mezzo: fuori è quasi certamente un errore di numeri. */
const BPM_RAMPA_MIN = 20
const BPM_RAMPA_MAX = 400

const scrivi = (x: number, decimali: number) => String(Math.round(x * 10 ** decimali) / 10 ** decimali).replace('.', ',')

/** Il BPM che c'è all'inizio della battuta in cui finisce una rampa di `battute` battute da `a`. */
export const bpmDopoTratto = (g: Griglia, a: number, battute: number): number =>
  tempoDi(g, battutaPiuVicina(g, a) + battute).bpm

/**
 * Accelerando o rallentando tra due «uno»: la battuta più vicina ad `a` va ad `a`, e `battute`
 * battute dopo cade a `b`. In mezzo il tempo va per gradi (marcatore con `graduale`) da un BPM di
 * partenza, calcolato perché le battute durino quanto il tratto, fino a `bpmArrivo`, che è anche
 * il tempo di quelle dopo. Con il BPM di arrivo che c'era (`bpmDopoTratto`) le battute dopo non
 * cambiano durata, come in `daDueBattute`.
 */
export function conRampa(g: Griglia, a: number, b: number, battute: number, bpmArrivo: number): EsitoRampa {
  if (!Number.isFinite(a) || !Number.isFinite(b) || b <= a) return { errore: 'Il tratto deve avere una fine dopo il suo inizio.' }
  if (!Number.isInteger(battute) || battute < 1) return { errore: 'Servono almeno una battuta, intera, nel tratto.' }
  if (!Number.isFinite(bpmArrivo) || bpmArrivo <= 0) return { errore: 'Il BPM di arrivo deve essere più di zero.' }
  const n = battutaPiuVicina(g, a)
  const fine = n + battute
  const ferma = spostaBattuta(g, n, a, false)
  const battiti = battitiDi(ferma, n)
  // la prima battuta si scrive al decimillesimo: la rampa parte da dove è davvero la battuta n
  const durata = b - inizioBattuta(ferma, n)
  // durata = 120·battiti / (bpm_da + bpm_a), come ramp_offset_s in domain/grid.py
  const somma = (120 * battute * battiti) / durata
  const bpmDa = somma - bpmArrivo
  const prefisso = `Con ${battute} ${battute === 1 ? 'battuta' : 'battute'} in ${scrivi(durata, 2)} s il BPM di partenza verrebbe ${scrivi(bpmDa, 1)}`
  if (bpmDa <= 0) return { errore: `${prefisso}: il BPM di arrivo deve stare sotto ${scrivi(somma, 1)}. Abbassalo, o cambia le battute.` }
  if (bpmDa < BPM_RAMPA_MIN || bpmDa > BPM_RAMPA_MAX)
    return { errore: `${prefisso}, fuori da ${BPM_RAMPA_MIN}–${BPM_RAMPA_MAX}. Cambia il BPM di arrivo o le battute.` }
  const dopo = { ...tempoDi(ferma, fine), bpm: bpmArrivo }
  const fuori = ferma.marcatori.filter((m) => m.battuta < n || m.battuta > fine)
  return { griglia: conMarcatori(ferma, [...fuori, { battuta: n, bpm: bpmDa, battiti, graduale: true }, dopo]) }
}
