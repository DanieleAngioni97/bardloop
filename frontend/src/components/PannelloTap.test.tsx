import { isValidElement, type ReactElement, type ReactNode } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { misuraTap } from '../lib/tapTempo'
import { VistaTap } from './PannelloTap'

type Elemento = ReactElement<{ onClick?: () => void; disabled?: boolean; children?: ReactNode }>

/** Il pulsante col testo dato, cercato nell'albero degli elementi (la vista è una funzione pura). */
function pulsante(nodo: ReactNode, testo: string): Elemento | null {
  if (Array.isArray(nodo)) {
    for (const figlio of nodo) {
      const trovato = pulsante(figlio, testo)
      if (trovato) return trovato
    }
    return null
  }
  if (!isValidElement(nodo)) return null
  const el = nodo as Elemento
  if (el.type === 'button' && renderToStaticMarkup(<>{el.props.children}</>) === testo) return el
  return pulsante(el.props.children, testo)
}

describe('misuraTap', () => {
  it('conta i tocchi e dà il BPM solo da quattro, arrotondato al decimo', () => {
    expect(misuraTap([])).toEqual({ tocchi: 0, bpm: null })
    expect(misuraTap([0, 900, 1800])).toEqual({ tocchi: 3, bpm: null })
    expect(misuraTap([0, 900, 1800, 2700])).toEqual({ tocchi: 4, bpm: 66.7 })
    expect(misuraTap([0, 1000, 2000, 3000, 4000])).toEqual({ tocchi: 5, bpm: 60 })
  })
})

describe('VistaTap', () => {
  const props = (extra: Partial<Parameters<typeof VistaTap>[0]> = {}) => ({
    tasto: 'T',
    tocchi: 0,
    bpm: null,
    onTap: vi.fn(),
    onUsa: vi.fn(),
    ...extra,
  })

  it('il pulsante Tap dice il tasto nel tooltip', () => {
    const markup = renderToStaticMarkup(<VistaTap {...props({ tasto: 'T' })} />)
    expect(markup).toContain('>Tap</button>')
    expect(markup).toMatch(/title="[^"]*\(tasto T\)"/)
  })

  it('senza tocchi invita a battere; con pochi dice quanti ne mancano; «Usa» non si può premere', () => {
    expect(renderToStaticMarkup(<VistaTap {...props()} />)).toContain('Batti a tempo con la musica')
    const pochi = renderToStaticMarkup(<VistaTap {...props({ tocchi: 2 })} />)
    expect(pochi).toContain('2 tocchi, ne servono 4')
    const vista = VistaTap(props({ tocchi: 2 }))
    expect(pulsante(vista, 'Usa')?.props.disabled).toBe(true)
  })

  it('con un BPM misurato lo mostra con la virgola e i tocchi; «Usa» lo applica', () => {
    const onUsa = vi.fn()
    const p = props({ tocchi: 6, bpm: 66.7, onUsa })
    expect(renderToStaticMarkup(<VistaTap {...p} />)).toContain('66,7 BPM, 6 tocchi')
    const usa = pulsante(VistaTap(p), 'Usa')!
    expect(usa.props.disabled).toBeFalsy()
    usa.props.onClick?.()
    expect(onUsa).toHaveBeenCalledWith(66.7)
  })

  it('un BPM intero non ha la virgola', () => {
    expect(renderToStaticMarkup(<VistaTap {...props({ tocchi: 5, bpm: 60 })} />)).toContain('60 BPM, 5 tocchi')
  })

  it('Tap chiama onTap', () => {
    const onTap = vi.fn()
    pulsante(VistaTap(props({ onTap })), 'Tap')!.props.onClick?.()
    expect(onTap).toHaveBeenCalledTimes(1)
  })
})
