/** Larghezza massima, in pixel reali, che un canvas del browser disegna senza sparire. */
export const PIXEL_MASSIMI = 32000

/** I livelli di zoom (pixel al secondo), dalla vista d'insieme ai singoli colpi. */
export const LIVELLI_ZOOM = [2, 5, 10, 20, 40, 80, 160, 320, 640, 1000, 2000]

/**
 * Larghezza di ogni tessera di forma d'onda (un canvas ciascuna), in pixel CSS: con dpr fino a 15
 * resta sotto il limite del canvas, e a ogni zoom se ne disegnano solo poche, quelle in vista.
 */
export const LARGHEZZA_TESSERA = 2048

/** Larghezza massima della vista scorrevole: oltre, i browser (WebKit in testa) smettono di disegnare. */
const LARGHEZZA_MASSIMA = 16_000_000

/** Con questi picchi al secondo la forma d'onda a bassa risoluzione smette di bastare. */
const PICCHI_BASSI_AL_SECONDO = 100

/** Quanta rotella (o pinch) vale un livello di zoom. */
const ROTELLA_PER_PASSO = 40

export type Tessera = { indice: number; x: number; larghezza: number }

/** Gli zoom con cui la vista dell'intero brano ha una larghezza che il browser regge; almeno il più piccolo. */
export function zoomPossibili(durata: number, livelli: number[]): number[] {
  const validi = livelli.filter((z) => durata * z <= LARGHEZZA_MASSIMA)
  return validi.length ? validi : livelli.slice(0, 1)
}

/** I pixel al secondo che la vista usa davvero con il livello di zoom `zoom`: su un brano lungo i livelli alti non ci sono. */
export function pixelAlSecondoVista(durata: number, zoom: number): number {
  const livelli = zoomPossibili(durata, LIVELLI_ZOOM)
  return livelli[Math.min(zoom, livelli.length - 1)]
}

/**
 * Il livello di zoom dopo `passi` passi (positivi: più vicino), tenuto tra il primo e l'ultimo.
 * `zoom` può già essere oltre l'ultimo livello (cambiando brano i livelli possibili diminuiscono).
 */
export function livelloDopoPassi(zoom: number, passi: number, numeroLivelli: number): number {
  return Math.max(0, Math.min(numeroLivelli - 1, Math.min(zoom, numeroLivelli - 1) + passi))
}

/** La tessera `indice` di un'onda larga `larghezzaTotale` pixel; l'ultima può essere più stretta. */
export function tessera(indice: number, larghezzaTotale: number): Tessera {
  const x = indice * LARGHEZZA_TESSERA
  return { indice, x, larghezza: Math.max(0, Math.min(LARGHEZZA_TESSERA, larghezzaTotale - x)) }
}

/** Le tessere (da..a comprese) che coprono la vista più un margine per lato, senza uscire dall'onda. */
export function intervalloTessere(
  larghezzaTotale: number,
  scorrimento: number,
  larghezzaVista: number,
  margine: number,
): { da: number; a: number } {
  const ultima = Math.max(0, Math.ceil(larghezzaTotale / LARGHEZZA_TESSERA) - 1)
  const indice = (x: number) => Math.min(ultima, Math.max(0, Math.floor(x / LARGHEZZA_TESSERA)))
  return { da: indice(scorrimento - margine), a: indice(scorrimento + larghezzaVista + margine) }
}

/** Il dpr con cui si disegna una tessera: quello dello schermo, ma mai oltre il limite del canvas. */
export function dprTessera(dpr: number): number {
  return Math.min(dpr, PIXEL_MASSIMI / LARGHEZZA_TESSERA)
}

/** Larghezza in pixel reali del canvas di una tessera. */
export function pixelRealiTessera(t: Tessera, dpr: number): number {
  return Math.ceil(t.larghezza * dprTessera(dpr))
}

/** La x, dentro la tessera, di un punto dell'onda intera. */
export function xNellaTessera(x: number, t: Tessera): number {
  return x - t.x
}

/**
 * I segni del righello che toccano la tessera: la x del segno cade nella tessera, o fino a 80 px prima,
 * perché il numero della battuta sporge a destra della sua linea.
 */
export function segniDellaTessera<S extends { t: number }>(segni: S[], pixelAlSecondo: number, t: Tessera): S[] {
  return segni.filter((s) => {
    const x = Math.round(s.t * pixelAlSecondo)
    return x >= t.x - 80 && x < t.x + t.larghezza
  })
}

/** Lo scorrimento che, dopo lo zoom, lascia l'istante `t` alla stessa x della vista. */
export function scorrimentoDopoZoom(t: number, xInVista: number, pixelAlSecondo: number): number {
  return Math.max(0, t * pixelAlSecondo - xInVista)
}

/** Trasforma la rotella (Ctrl/Cmd o pinch) in passi di zoom: positivi avvicinano. `resto` va riportato al giro dopo. */
export function passiDaRotella(accumulato: number, deltaY: number): { passi: number; resto: number } {
  const totale = accumulato + deltaY
  const passi = Math.trunc(-totale / ROTELLA_PER_PASSO)
  return { passi, resto: totale + passi * ROTELLA_PER_PASSO }
}

/** A questo zoom i picchi a 100 al secondo sarebbero blocchi larghi: servono quelli più fitti. */
export function servonoPicchiFini(pixelAlSecondo: number): boolean {
  return pixelAlSecondo > PICCHI_BASSI_AL_SECONDO
}

/**
 * Come Reaper durante la riproduzione: se la testina esce dalla vista, la vista gira pagina
 * e la riporta vicino al bordo sinistro. Restituisce il nuovo scorrimento, o null se va bene così.
 */
export function scorrimentoPerSeguire(x: number, scorrimento: number, larghezza: number): number | null {
  if (x >= scorrimento && x <= scorrimento + larghezza * 0.95) return null
  return Math.max(0, x - larghezza * 0.1)
}

export const ALTEZZA_ONDA = { minima: 60, massima: 400, iniziale: 120 }

/** L'altezza della forma d'onda dal valore salvato, dentro i limiti; senza valore, quella iniziale. */
export function altezzaOnda(salvata: string | null): number {
  const n = Number(salvata)
  if (salvata === null || !Number.isFinite(n)) return ALTEZZA_ONDA.iniziale
  return Math.round(Math.min(ALTEZZA_ONDA.massima, Math.max(ALTEZZA_ONDA.minima, n)))
}
