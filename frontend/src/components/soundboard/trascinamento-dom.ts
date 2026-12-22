/** Le misure sul DOM del trascinamento dei riquadri: dove stanno i bersagli, chi scorre, da dove parte l'animazione. */
import type { Bersaglio, Rettangolo } from '../../lib/trascina-soundboard'

/**
 * Il rettangolo di un elemento senza lo spostamento (translate) che ha in questo momento: l'anteprima scosta i
 * vicini di qualche pixel, e se i bersagli seguissero lo scostamento il puntatore li farebbe ballare.
 */
export function rettangoloBase(el: Element): Rettangolo {
  const r = el.getBoundingClientRect()
  const trasformazione = getComputedStyle(el).transform
  const m = trasformazione && trasformazione !== 'none' ? new DOMMatrix(trasformazione) : null
  const dx = m?.m41 ?? 0
  const dy = m?.m42 ?? 0
  return { left: r.left - dx, top: r.top - dy, right: r.right - dx, bottom: r.bottom - dy }
}

/** Tutto ciò che può ricevere un riquadro, nell'ordine in cui conta: riquadri, celle, intestazioni, scene. */
export function raccogliBersagli(radice: Element, escludi: string, conScene: boolean): Bersaglio[] {
  const bersagli: Bersaglio[] = []
  radice.querySelectorAll<HTMLElement>('[data-id]').forEach((el) => {
    const id = el.dataset.id
    const gruppo = el.closest<HTMLElement>('[data-gruppo]')?.dataset.gruppo
    if (id && gruppo !== undefined && id !== escludi) bersagli.push({ tipo: 'suono', id, gruppo, rett: rettangoloBase(el) })
  })
  radice.querySelectorAll<HTMLElement>('[data-vuota]').forEach((el) => {
    bersagli.push({ tipo: 'vuota', gruppo: el.dataset.vuota ?? '', rett: rettangoloBase(el) })
  })
  radice.querySelectorAll<HTMLElement>('[data-testa]').forEach((el) => {
    bersagli.push({ tipo: 'testa', gruppo: el.dataset.testa ?? '', rett: rettangoloBase(el) })
  })
  if (conScene) {
    document.querySelectorAll<HTMLElement>('[data-scena]').forEach((el) => {
      bersagli.push({ tipo: 'scena', id: el.dataset.scena ?? '', rett: rettangoloBase(el) })
    })
  }
  return bersagli
}

/** L'elemento che scorre sopra la griglia (la pagina, se non ce n'è uno suo). */
export function trovaScorrevole(da: Element): Element {
  for (let el = da.parentElement; el; el = el.parentElement) {
    const { overflowY } = getComputedStyle(el)
    if ((overflowY === 'auto' || overflowY === 'scroll') && el.scrollHeight > el.clientHeight) return el
  }
  return document.scrollingElement ?? document.documentElement
}

/** Da quanto lontano dal bordo parte lo scorrimento automatico, in pixel. */
const SOGLIA_SCORRIMENTO = 56
const PASSO_MASSIMO = 16

/** Di quanto scorrere (px per fotogramma, negativo = su) con il puntatore a quell'altezza; 0 lontano dai bordi. */
export function passoDiScorrimento(y: number, alto: number, basso: number): number {
  if (y < alto + SOGLIA_SCORRIMENTO) return -PASSO_MASSIMO * Math.min(1, (alto + SOGLIA_SCORRIMENTO - y) / SOGLIA_SCORRIMENTO)
  if (y > basso - SOGLIA_SCORRIMENTO) return PASSO_MASSIMO * Math.min(1, (y - (basso - SOGLIA_SCORRIMENTO)) / SOGLIA_SCORRIMENTO)
  return 0
}

export const riduceMovimento = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** Dove stanno ora i riquadri: da qui, dopo lo spostamento, ognuno scivola al posto nuovo. */
export function posizioni(radice: Element): Map<string, DOMRect> {
  const m = new Map<string, DOMRect>()
  radice.querySelectorAll<HTMLElement>('[data-id]').forEach((el) => {
    if (el.dataset.id) m.set(el.dataset.id, el.getBoundingClientRect())
  })
  return m
}

/** Fa scivolare ogni riquadro dalla posizione di prima a quella di adesso. */
export function scivolaDa(radice: Element, prima: Map<string, DOMRect>): void {
  if (riduceMovimento()) return
  radice.querySelectorAll<HTMLElement>('[data-id]').forEach((el) => {
    const a = el.dataset.id ? prima.get(el.dataset.id) : undefined
    if (!a) return
    const b = el.getBoundingClientRect()
    const dx = a.left - b.left
    const dy = a.top - b.top
    if (!dx && !dy) return
    el.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: 'none' }], {
      duration: 220,
      easing: 'cubic-bezier(0.23, 1, 0.32, 1)',
    })
  })
}
