import { isValidElement, type ReactElement, type ReactNode } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { durataAvviso } from '../../lib/pagina-soundboard'
import { VistaAvviso } from './AvvisoAnnulla'

type Elemento = ReactElement<{ onClick?: () => void; children?: ReactNode }>

function pulsante(nodo: ReactNode): Elemento | null {
  if (Array.isArray(nodo)) {
    for (const figlio of nodo) {
      const trovato = pulsante(figlio)
      if (trovato) return trovato
    }
    return null
  }
  if (!isValidElement(nodo)) return null
  const el = nodo as Elemento
  if (el.type === 'button') return el
  return pulsante(el.props.children)
}

describe('VistaAvviso', () => {
  it('senza avviso non disegna niente', () => {
    expect(renderToStaticMarkup(<VistaAvviso avviso={null} tastoAnnulla="Ctrl+Z" />)).toBe('')
  })

  it('un avviso con Annulla dice cosa è successo e offre il pulsante col suo tasto', () => {
    const annulla = vi.fn()
    const avviso = { id: 1, testo: 'Eliminato «Porta che cigola»', annulla }
    const markup = renderToStaticMarkup(<VistaAvviso avviso={avviso} tastoAnnulla="Ctrl+Z" />)
    expect(markup).toContain('role="status"')
    expect(markup).toContain('Eliminato «Porta che cigola»')
    expect(markup).toContain('Annulla')
    expect(markup).toContain('<kbd>Ctrl+Z</kbd>')
    pulsante(VistaAvviso({ avviso, tastoAnnulla: 'Ctrl+Z' }))!.props.onClick!()
    expect(annulla).toHaveBeenCalledTimes(1)
  })

  it('un avviso senza Annulla non ha pulsanti', () => {
    const markup = renderToStaticMarkup(<VistaAvviso avviso={{ id: 2, testo: 'Tasti in ordine' }} tastoAnnulla="Ctrl+Z" />)
    expect(markup).toContain('Tasti in ordine')
    expect(markup).not.toContain('<button')
  })
})

describe('durataAvviso', () => {
  it('chi può annullare resta di più', () => {
    expect(durataAvviso(true)).toBeGreaterThan(durataAvviso(false))
  })
})
