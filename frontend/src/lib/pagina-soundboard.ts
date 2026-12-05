/**
 * Logica pura della pagina della soundboard: tasti dei riquadri, gruppi, scene e quale gesto
 * da tastiera vale in quale momento (Suona o Modifica). Niente interfaccia; ogni funzione
 * restituisce una soundboard nuova, o la stessa se non cambia niente.
 */
import { corrente, type Cronologia } from './cronologia'
import { primoTastoLibero, sposta, tastiAssegnati, type Direzione } from './modifica-soundboard'
import { etichettaTasto, type Sistema } from './scorciatoie'
import { gestoreTastiSoundboard, type AzioneSoundboard, type TastoPremuto } from './tasti-soundboard'
import { INTERVALLO_SPARSO, nuovoId, type Soundboard, type Suono, type TipoSuono } from './soundboard'

export type Momento = 'suona' | 'modifica'

/** Quanto resta in vista un avviso: chi può annullare ha il tempo di leggere e decidere. */
export const durataAvviso = (conAnnulla: boolean): number => (conAnnulla ? 7000 : 3500)

/** Un tasto col modificatore, scritto per il sistema: «Cmd+Z» su Mac, «Ctrl+Z» altrove. */
export const tastoConMod = (lettera: string, sistema: Sistema): string => `${etichettaTasto('Mod', sistema)}+${lettera}`

/**
 * Aggiunge suoni in fondo ai loro gruppi (anche nuovi): ognuno prende il primo tasto libero, se ce n'è.
 * Con `indice` si fermano a quel posto tra i suoni del gruppo (nell'ordine in cui arrivano).
 */
export function aggiungiConTasti(t: Soundboard, nuovi: Suono[], indice?: number): Soundboard {
  let base = t
  for (const s of nuovi) {
    const gruppi = base.gruppi.includes(s.gruppo) ? base.gruppi : [...base.gruppi, s.gruppo]
    base = { ...base, gruppi, suoni: [...base.suoni, { ...s, tasto: primoTastoLibero(base) }] }
  }
  if (indice === undefined) return base
  return nuovi.reduce((r, s, k) => sposta(r, s.id, s.gruppo, indice + k), base)
}

/** Il suono entra in una scena col suo volume; già dentro, o scena o suono che non ci sono: non cambia niente. */
export function aggiungiAScena(t: Soundboard, suono: string, scena: string): Soundboard {
  const mio = t.suoni.find((s) => s.id === suono)
  const sc = t.scene.find((x) => x.id === scena)
  if (!mio || !sc || suono in sc.suoni) return t
  return { ...t, scene: t.scene.map((x) => (x === sc ? { ...x, suoni: { ...x.suoni, [suono]: mio.volume } } : x)) }
}

/** Cambia il tipo di un suono: uno sparso che non ha ancora l'intervallo prende quello di partenza. */
export function conTipo(t: Soundboard, suono: string, tipo: TipoSuono): Soundboard {
  const mio = t.suoni.find((s) => s.id === suono)
  if (!mio || mio.tipo === tipo) return t
  const nuovo: Suono = { ...mio, tipo, ...(tipo === 'sparso' && !mio.intervallo_s ? { intervallo_s: INTERVALLO_SPARSO } : {}) }
  return { ...t, suoni: t.suoni.map((s) => (s === mio ? nuovo : s)) }
}

/**
 * La soundboard che torna dal server (rimessa in ordine, o quella di prima dopo un rifiuto) prende il posto
 * dell'ultimo passo della cronologia: non è un gesto dell'utente, quindi non è un passo in più.
 */
export function sostituisciCorrente(c: Cronologia<Soundboard>, tavola: Soundboard): Cronologia<Soundboard> {
  if (corrente(c) === tavola) return c
  return { ...c, voci: c.voci.map((v, i) => (i === c.indice ? { ...v, stato: tavola } : v)) }
}

/** Il suono che un tasto fa partire; in Modifica nessuno, perché lì i riquadri si sistemano e basta. */
export function suonoDelTasto(t: Soundboard, key: string, modifica: boolean): string | null {
  if (modifica) return null
  const k = key.toLowerCase()
  return [...tastiAssegnati(t)].find(([, tasto]) => tasto === k)?.[0] ?? null
}

/** Un gruppo in fondo, con un nome che nessun altro ha: «Nuovo gruppo», «Nuovo gruppo 2»… */
export function aggiungiGruppo(t: Soundboard): { tavola: Soundboard; nome: string } {
  const presenti = new Set(t.gruppi.map((g) => g.toLowerCase()))
  let nome = 'Nuovo gruppo'
  for (let n = 2; presenti.has(nome.toLowerCase()); n++) nome = `Nuovo gruppo ${n}`
  return { tavola: { ...t, gruppi: [...t.gruppi, nome] }, nome }
}

export type EsitoRinomina = { esito: 'ok'; tavola: Soundboard } | { esito: 'uguale' | 'vuoto' | 'esiste' }

/** Il gruppo cambia nome e i suoi suoni lo seguono. Un nome già usato (senza badare alle maiuscole) non vale. */
export function rinominaGruppo(t: Soundboard, vecchio: string, nuovo: string): EsitoRinomina {
  const nome = nuovo.trim()
  if (!nome) return { esito: 'vuoto' }
  if (nome === vecchio) return { esito: 'uguale' }
  if (t.gruppi.some((g) => g !== vecchio && g.toLowerCase() === nome.toLowerCase())) return { esito: 'esiste' }
  if (!t.gruppi.includes(vecchio)) return { esito: 'uguale' }
  return {
    esito: 'ok',
    tavola: {
      ...t,
      gruppi: t.gruppi.map((g) => (g === vecchio ? nome : g)),
      suoni: t.suoni.map((s) => (s.gruppo === vecchio ? { ...s, gruppo: nome } : s)),
    },
  }
}

/**
 * Toglie un gruppo: i suoi suoni passano in coda al gruppo prima (al successivo, se era il primo).
 * Una soundboard ha almeno un gruppo: l'ultimo non si toglie (null, come per un gruppo che non c'è).
 */
export function eliminaGruppo(t: Soundboard, gruppo: string): { tavola: Soundboard; verso: string; spostati: number } | null {
  const i = t.gruppi.indexOf(gruppo)
  if (i < 0 || t.gruppi.length < 2) return null
  const verso = t.gruppi[i === 0 ? 1 : i - 1]
  const daSpostare = t.suoni.filter((s) => s.gruppo === gruppo)
  const spostata = daSpostare.reduce((acc, s) => sposta(acc, s.id, verso, Infinity), t)
  return { tavola: { ...spostata, gruppi: spostata.gruppi.filter((g) => g !== gruppo) }, verso, spostati: daSpostare.length }
}

/** Una scena coi suoni accesi, al volume di ora (o a quello del suono). `id` è quello della scena. */
export function scenaDaAccesi(
  t: Soundboard,
  accesi: string[],
  volumi: Record<string, number>,
  id: string = nuovoId('scena'),
): { tavola: Soundboard; id: string } {
  const suoni = Object.fromEntries(accesi.map((s) => [s, volumi[s] ?? t.suoni.find((x) => x.id === s)?.volume ?? 0.8]))
  return { tavola: { ...t, scene: [...t.scene, { id, nome: `Scena ${t.scene.length + 1}`, suoni }] }, id }
}

export function rinominaScena(t: Soundboard, id: string, nome: string): Soundboard {
  const pulito = nome.trim()
  const scena = t.scene.find((s) => s.id === id)
  if (!pulito || !scena || scena.nome === pulito) return t
  return { ...t, scene: t.scene.map((s) => (s.id === id ? { ...s, nome: pulito } : s)) }
}

export function eliminaScena(t: Soundboard, id: string): Soundboard {
  return t.scene.some((s) => s.id === id) ? { ...t, scene: t.scene.filter((s) => s.id !== id) } : t
}

/** Un tasto premuto e dove ha il fuoco chi l'ha premuto. */
export type TastoPagina = TastoPremuto & {
  /** Un campo di testo o una tendina: i tasti sono suoi */
  inCampo: boolean
  /** Un qualunque input, anche un cursore di volume: Canc e Invio non sono della pagina */
  inInput: boolean
  /** Un pulsante, un link o una tendina che non è un riquadro: l'Invio è suo */
  suAltroPulsante: boolean
}

export type ContestoPagina = {
  modifica: boolean
  /** L'Ispettore aspetta il tasto nuovo del suono */
  ascolto: boolean
  /** Il suono scelto, se c'è */
  scelto: string | null
  /** In Suona, l'Ispettore è aperto per un ritocco veloce */
  ritocco: boolean
  /** Un pannello, la ricerca o un dialogo sopra la griglia */
  stratoAperto: boolean
}

export type AzionePagina =
  | { tipo: 'soundboard'; azione: AzioneSoundboard; direzione?: Direzione; suono?: string }
  | { tipo: 'tasto'; tasto: string }
  | { tipo: 'tasto-esci' | 'chiudi-ritocco' | 'ignora' }

/**
 * Cosa vuol dire un tasto sulla pagina della soundboard, o null se non è affare suo. Il grosso lo decide
 * `gestoreTastiSoundboard` (tasti-soundboard.ts, l'elenco unico delle scorciatoie); qui si aggiungono
 * il tasto nuovo del suono (l'Ispettore è in ascolto), Esc che chiude il ritocco veloce, e il fuoco
 * su un campo che tiene per sé Canc e Invio.
 */
export function azioneDellaPagina(e: TastoPagina, c: ContestoPagina): AzionePagina | null {
  const mod = e.metaKey || e.ctrlKey
  if (c.ascolto && !mod) {
    if (e.key === 'Escape') return { tipo: 'tasto-esci' }
    if (e.key === 'Tab') return null
    return [...e.key].length === 1 ? { tipo: 'tasto', tasto: e.key.toLowerCase() } : { tipo: 'ignora' }
  }
  if (e.key === 'Escape' && !c.modifica && c.ritocco && !c.stratoAperto && !e.inCampo) return { tipo: 'chiudi-ritocco' }
  const azione = gestoreTastiSoundboard(e, {
    momento: c.modifica ? 'modifica' : 'suona',
    selezionato: c.scelto,
    scrivendo: e.inCampo,
    stratoAperto: c.stratoAperto,
    fuocoSuPulsante: e.suAltroPulsante,
  })
  if (!azione) return null
  if ((azione.azione === 'elimina-suono' || azione.azione === 'rinomina-suono') && e.inInput) return null
  return { tipo: 'soundboard', ...azione }
}
