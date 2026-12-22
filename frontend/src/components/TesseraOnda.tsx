import { useLayoutEffect, useMemo, useRef } from 'react'
import type { SegnoRighello } from '../lib/tempo'
import { dprTessera, pixelRealiTessera, segniDellaTessera, tessera as creaTessera, xNellaTessera } from '../lib/vista'

type Props = {
  /** Quale tessera, e quanto è larga l'onda intera in pixel */
  indice: number
  larghezzaTotale: number
  altezza: number
  picchi: number[]
  puntiAlSecondo: number
  pixelAlSecondo: number
  /** I segni del righello dell'onda intera, calcolati una volta da chi disegna le tessere */
  segni: SegnoRighello[]
  /** Cambia con il tema: i colori si rileggono e la tessera si ridisegna */
  tema: number
}

/** Colori presi dal tema, così il disegno su canvas resta coerente con il CSS. */
function colore(nome: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(nome).trim()
}

/**
 * Un pezzo dell'onda, largo al massimo LARGHEZZA_TESSERA pixel: un solo canvas per tutto il brano
 * supererebbe il limite del browser a zoom alto. Disegna righello, picchi e numeri di battuta
 * della sua fetta, alle stesse x che hanno i segnaposti, le linee e la testina sull'onda intera.
 */
export function TesseraOnda({ indice, larghezzaTotale, altezza, picchi, puntiAlSecondo, pixelAlSecondo, segni: tuttiISegni, tema }: Props) {
  const tela = useRef<HTMLCanvasElement>(null)
  const tessera = useMemo(() => creaTessera(indice, larghezzaTotale), [indice, larghezzaTotale])

  // prima del paint: impostare width/height svuota il canvas, e con useEffect ci sarebbe un frame vuoto a ogni zoom o scorrimento
  useLayoutEffect(() => {
    const canvas = tela.current
    if (!canvas || tessera.larghezza <= 0) return
    const dpr = dprTessera(window.devicePixelRatio || 1)
    canvas.width = pixelRealiTessera(tessera, window.devicePixelRatio || 1)
    canvas.height = Math.ceil(altezza * dpr)
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.scale(canvas.width / tessera.larghezza, canvas.height / altezza)
    ctx.clearRect(0, 0, tessera.larghezza, altezza)
    const x0 = tessera.x
    const x1 = tessera.x + tessera.larghezza
    const px = (x: number) => xNellaTessera(x, tessera)

    // righello come in Reaper: la riga del «uno» piena, i battiti leggeri, il numero in basso
    const segni = segniDellaTessera(tuttiISegni, pixelAlSecondo, tessera)
    for (const s of segni) {
      ctx.fillStyle = colore(s.tipo === 'battuta' ? '--linea-forte' : '--linea')
      ctx.globalAlpha = s.tipo === 'battuta' ? 1 : 0.6
      ctx.fillRect(px(Math.round(s.t * pixelAlSecondo)), 0, 1, altezza)
    }
    ctx.globalAlpha = 1

    const meta = altezza / 2
    ctx.fillStyle = colore('--onda')
    const passo = pixelAlSecondo / puntiAlSecondo
    if (passo >= 1) {
      const da = Math.max(0, Math.floor(x0 / passo))
      const a = Math.min(picchi.length, Math.ceil(x1 / passo))
      for (let i = da; i < a; i++) {
        const h = Math.max(1, picchi[i] * (meta - 6))
        ctx.fillRect(px(i * passo), meta - h, Math.max(1, passo - 0.5), h * 2)
      }
    } else {
      const perPixel = puntiAlSecondo / pixelAlSecondo
      for (let x = x0; x < x1; x++) {
        const fetta = picchi.slice(Math.floor(x * perPixel), Math.floor((x + 1) * perPixel))
        const h = Math.max(1, Math.max(0, ...fetta) * (meta - 6))
        ctx.fillRect(px(x), meta - h, 1, h * 2)
      }
    }

    ctx.font = `600 10px ${colore('--corpo')}`
    ctx.textBaseline = 'bottom'
    for (const s of segni) {
      if (s.numero === null) continue
      const x = px(Math.round(s.t * pixelAlSecondo))
      const testo = String(s.numero)
      ctx.fillStyle = colore('--notte')
      ctx.fillRect(x + 1, altezza - 13, ctx.measureText(testo).width + 6, 13)
      ctx.fillStyle = colore('--tenue')
      ctx.fillText(testo, x + 4, altezza - 1)
    }
  }, [tessera, altezza, picchi, puntiAlSecondo, pixelAlSecondo, tuttiISegni, tema])

  return (
    <canvas
      ref={tela}
      className="tessera-onda"
      style={{ left: tessera.x, width: tessera.larghezza, height: altezza }}
      aria-hidden="true"
    />
  )
}
