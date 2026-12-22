/**
 * Logica pura dell'editing della soundboard: cronologia, spostamenti, tasti stabili, nomi
 * dall'importazione e navigazione con le frecce. Niente interfaccia; ogni funzione restituisce una
 * soundboard nuova, o la stessa se non cambia niente.
 */
import { corrente, fai, type Cronologia } from './cronologia'
import { nomeDaFile, nuovoId, suoniInOrdine, TASTI_RIQUADRI, type Soundboard, type Suono, type Variante } from './soundboard'

// ---- Cronologia ----
// Annulla, ripristina e limite sono quelli di `cronologia.ts` (LIMITE_VOCI): qui si aggiunge solo
// il confronto per valore, così una soundboard identica non crea un passo.

function uguali(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (typeof a !== 'object' || typeof b !== 'object' || a === null || b === null) return false
  if (Array.isArray(a) !== Array.isArray(b)) return false
  const ka = Object.keys(a)
  const kb = Object.keys(b)
  if (ka.length !== kb.length) return false
  return ka.every((k) => k in b && uguali((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k]))
}

/** Aggiunge un passo con la soundboard com'è ora; nessun passo se non è cambiata, e il ripristino si azzera. */
export function registra(c: Cronologia<Soundboard>, tavola: Soundboard, etichetta: string): Cronologia<Soundboard> {
  return uguali(tavola, corrente(c)) ? c : fai(c, tavola, etichetta)
}

// ---- Tasti stabili ----

export type EsitoTasto =
  | { esito: 'assegnato'; tavola: Soundboard }
  /** Il tasto è di un altro suono: `scambio` è la soundboard con i due tasti scambiati, da usare se l'utente accetta */
  | { esito: 'occupato'; da: Suono; scambio: Soundboard }
  | { esito: 'non-valido' }
  | { esito: 'suono-mancante' }

/** I tasti di ogni suono che ne ha uno, per id del suono. */
export function tastiAssegnati(t: Soundboard): Map<string, string> {
  return new Map(t.suoni.flatMap((s) => (s.tasto ? [[s.id, s.tasto.toLowerCase()] as [string, string]] : [])))
}

/** Il primo tasto dei riquadri (nell'ordine della tastiera) che nessun suono usa; null se sono finiti. */
export function primoTastoLibero(t: Soundboard): string | null {
  const usati = new Set(tastiAssegnati(t).values())
  return TASTI_RIQUADRI.find((k) => !usati.has(k)) ?? null
}

/** Dà un tasto a un suono (o lo toglie con null). Se è già di un altro suono non cambia niente: propone lo scambio. */
export function assegnaTasto(t: Soundboard, suono: string, tasto: string | null): EsitoTasto {
  const mio = t.suoni.find((s) => s.id === suono)
  if (!mio) return { esito: 'suono-mancante' }
  const cambia = (cambi: Record<string, string | null>): Soundboard => ({
    ...t,
    suoni: t.suoni.map((s) => (s.id in cambi ? { ...s, tasto: cambi[s.id] } : s)),
  })
  if (tasto === null) return { esito: 'assegnato', tavola: (mio.tasto ?? null) === null ? t : cambia({ [suono]: null }) }
  const k = tasto.toLowerCase()
  if (!TASTI_RIQUADRI.includes(k)) return { esito: 'non-valido' }
  if (mio.tasto?.toLowerCase() === k) return { esito: 'assegnato', tavola: t }
  const altro = t.suoni.find((s) => s.id !== suono && s.tasto?.toLowerCase() === k)
  if (!altro) return { esito: 'assegnato', tavola: cambia({ [suono]: k }) }
  return { esito: 'occupato', da: altro, scambio: cambia({ [suono]: k, [altro.id]: mio.tasto ?? null }) }
}

/** Rimette i tasti nell'ordine della griglia, come la tastiera; i suoni oltre il 33° e quelli fuori dalla griglia restano senza. */
export function riordinaTastiComeGriglia(t: Soundboard): Soundboard {
  const nuovi = new Map(suoniInOrdine(t).map((s, i) => [s.id, TASTI_RIQUADRI[i] ?? null]))
  const suoni = t.suoni.map((s) => {
    const k = nuovi.get(s.id) ?? null
    return (s.tasto ?? null) === k ? s : { ...s, tasto: k }
  })
  return suoni.every((s, i) => s === t.suoni[i]) ? t : { ...t, suoni }
}

// ---- Spostare, scambiare, duplicare, eliminare ----

/**
 * Porta un suono in un gruppo, alla posizione `indice` tra i suoni di quel gruppo (contati senza di lui:
 * 0 = in testa, oltre la fine = in coda). Il tasto lo segue. Gruppo o suono che non ci sono: non cambia niente.
 */
export function sposta(t: Soundboard, suono: string, gruppo: string, indice: number): Soundboard {
  const mio = t.suoni.find((s) => s.id === suono)
  if (!mio || !t.gruppi.includes(gruppo)) return t
  const resto = t.suoni.filter((s) => s !== mio)
  const nelGruppo = resto.filter((s) => s.gruppo === gruppo)
  const i = Number.isNaN(indice) ? nelGruppo.length : Math.min(nelGruppo.length, Math.max(0, Math.trunc(indice)))
  // si inserisce davanti al suono che ora sta a quel posto; in coda, dopo l'ultimo del gruppo
  const posto =
    i < nelGruppo.length ? resto.indexOf(nelGruppo[i]) : nelGruppo.length ? resto.indexOf(nelGruppo[i - 1]) + 1 : resto.length
  const spostato = mio.gruppo === gruppo ? mio : { ...mio, gruppo }
  const suoni = [...resto.slice(0, posto), spostato, ...resto.slice(posto)]
  return suoni.every((s, k) => s === t.suoni[k]) ? t : { ...t, suoni }
}

/** Due suoni si scambiano il posto nella griglia (anche tra gruppi); ognuno tiene il suo tasto. */
export function scambia(t: Soundboard, a: string, b: string): Soundboard {
  const ia = t.suoni.findIndex((s) => s.id === a)
  const ib = t.suoni.findIndex((s) => s.id === b)
  if (ia < 0 || ib < 0 || ia === ib) return t
  const sa = t.suoni[ia]
  const sb = t.suoni[ib]
  const suoni = [...t.suoni]
  suoni[ia] = sa.gruppo === sb.gruppo ? sb : { ...sb, gruppo: sa.gruppo }
  suoni[ib] = sa.gruppo === sb.gruppo ? sa : { ...sa, gruppo: sb.gruppo }
  return { ...t, suoni }
}

/**
 * Una copia subito dopo l'originale: stesso gruppo e stesse varianti, nome «… copia», tasto = primo tasto libero
 * o null. `id` è quello della copia (di norma nuovo); `id` del risultato è null se il suono non c'è.
 */
export function duplica(t: Soundboard, suono: string, id: string = nuovoId('suono')): { tavola: Soundboard; id: string | null } {
  const i = t.suoni.findIndex((s) => s.id === suono)
  if (i < 0) return { tavola: t, id: null }
  const originale = t.suoni[i]
  const base = originale.nome.replace(/ copia( \d+)?$/, '')
  const presenti = new Set(t.suoni.map((s) => s.nome))
  let nome = `${base} copia`
  for (let n = 2; presenti.has(nome); n++) nome = `${base} copia ${n}`
  const copia: Suono = { ...structuredClone(originale), id, nome, tasto: primoTastoLibero(t) }
  return { tavola: { ...t, suoni: [...t.suoni.slice(0, i + 1), copia, ...t.suoni.slice(i + 1)] }, id }
}

/** Toglie il suono e il suo id da tutte le scene, così non restano riferimenti orfani. */
export function elimina(t: Soundboard, suono: string): Soundboard {
  if (!t.suoni.some((s) => s.id === suono)) return t
  return {
    ...t,
    suoni: t.suoni.filter((s) => s.id !== suono),
    scene: t.scene.map((sc) => {
      if (!(suono in sc.suoni)) return sc
      return { ...sc, suoni: Object.fromEntries(Object.entries(sc.suoni).filter(([id]) => id !== suono)) }
    }),
  }
}

// ---- Importazione: nomi e doppioni ----

/** Dal nome del file al nome del suono: via cartelle ed estensione, trattini e underscore in spazi, maiuscola iniziale. */
export function nomePulito(file: string): string {
  const nome = nomeDaFile(file.split(/[\\/]/).pop() ?? '')
    .replace(/\s+/g, ' ')
    .trim()
  return nome || 'Suono'
}

/** Quello che il browser dice di un file scelto o trascinato (`File` ha già questi due campi). */
export type FileScelto = { name: string; size: number }

/** Un file già portato nella soundboard: com'era sul disco (nome e peso) e come l'ha registrato il server. */
export type Importazione = { nome: string; peso: number; file: string }

/**
 * Divide i file scelti tra nuovi e già importati: stesso nome e stesso peso di un'importazione di cui un suono usa
 * ancora il file registrato (o di un file che sta nella stessa scelta). `suono` è quello che lo usa, null se il doppione
 * è dentro la scelta. Evita che il server lo registri di nuovo come «Corvi 2».
 */
export function separaFileGiaImportati<F extends FileScelto>(
  files: F[],
  registro: readonly Importazione[],
  t: Soundboard,
): { nuovi: F[]; gia: { file: F; suono: Suono | null }[] } {
  const nuovi: F[] = []
  const gia: { file: F; suono: Suono | null }[] = []
  const visti = new Set<string>()
  for (const file of files) {
    const chiave = `${file.name}\u0000${file.size}`
    const registrato = registro.find((r) => r.nome === file.name && r.peso === file.size)
    const suono = registrato && t.suoni.find((s) => s.varianti.some((v) => v.file === registrato.file))
    if (suono) gia.push({ file, suono })
    else if (visti.has(chiave)) gia.push({ file, suono: null })
    else nuovi.push(file)
    visti.add(chiave)
  }
  return { nuovi, gia }
}

/**
 * Divide le varianti appena registrate tra nuove e già presenti: lo stesso id di file registrato è già in un suono
 * (o compare due volte nella scelta).
 */
export function separaVariantiGiaPresenti(
  t: Soundboard,
  varianti: Variante[],
): { nuove: Variante[]; presenti: { variante: Variante; suono: Suono | null }[] } {
  const nuove: Variante[] = []
  const presenti: { variante: Variante; suono: Suono | null }[] = []
  const visti = new Set<string>()
  for (const variante of varianti) {
    const suono = t.suoni.find((s) => s.varianti.some((v) => v.file === variante.file))
    if (suono) presenti.push({ variante, suono })
    else if (visti.has(variante.file)) presenti.push({ variante, suono: null })
    else nuove.push(variante)
    visti.add(variante.file)
  }
  return { nuove, presenti }
}

// ---- Navigazione con le frecce ----

export type Direzione = 'su' | 'giu' | 'sinistra' | 'destra'

/**
 * Il suono scelto dalle frecce (Alt+frecce) partendo da `da`. Ogni gruppo ha la sua griglia a `colonne` colonne;
 * i gruppi stanno uno sotto l'altro, quelli vuoti si saltano. Sinistra e destra seguono l'ordine di lettura,
 * anche a capo e tra gruppi; su e giù tengono la colonna (su una riga più corta, l'ultimo riquadro).
 * Ai bordi resta dov'è. Senza una partenza valida (nessuno scelto, o fuori dalla griglia) va al primo; null se non ce ne sono.
 */
export function suonoVicino(t: Soundboard, da: string | null, direzione: Direzione, colonne: number): string | null {
  const gruppi = t.gruppi.map((g) => t.suoni.filter((s) => s.gruppo === g).map((s) => s.id)).filter((g) => g.length > 0)
  const tutti = gruppi.flat()
  const n = Number.isFinite(colonne) ? Math.max(1, Math.floor(colonne)) : 1
  const gi = gruppi.findIndex((g) => da !== null && g.includes(da))
  if (da === null || gi < 0) return tutti[0] ?? null
  const gruppo = gruppi[gi]
  const k = gruppo.indexOf(da)
  const riga = Math.floor(k / n)
  const colonna = k % n
  switch (direzione) {
    case 'sinistra':
      return tutti[Math.max(0, tutti.indexOf(da) - 1)]
    case 'destra':
      return tutti[Math.min(tutti.length - 1, tutti.indexOf(da) + 1)]
    case 'giu': {
      const sotto = (riga + 1) * n
      if (sotto + colonna < gruppo.length) return gruppo[sotto + colonna]
      if (sotto < gruppo.length) return gruppo[gruppo.length - 1]
      const dopo = gruppi[gi + 1]
      return dopo ? dopo[Math.min(colonna, dopo.length - 1)] : da
    }
    case 'su': {
      if (riga > 0) return gruppo[(riga - 1) * n + colonna]
      const prima = gruppi[gi - 1]
      if (!prima) return da
      return prima[Math.min(Math.floor((prima.length - 1) / n) * n + colonna, prima.length - 1)]
    }
  }
}
