import type { ReactElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { PulsanteCasuale } from './PulsanteCasuale'

type Pulsante = ReactElement<{ onClick: () => void }>

const html = (acceso: boolean) => renderToStaticMarkup(<PulsanteCasuale acceso={acceso} azione={() => {}} />)

describe('PulsanteCasuale', () => {
  it('spento: non è premuto e dice cosa fa il clic', () => {
    const markup = html(false)
    expect(markup).toContain('aria-pressed="false"')
    expect(markup).toContain('aria-label="Riproduzione casuale spenta"')
    expect(markup).toContain('title="Attiva la riproduzione casuale"')
  })

  it('acceso: premuto, e il clic la spegne', () => {
    const markup = html(true)
    expect(markup).toContain('aria-pressed="true"')
    expect(markup).toContain('aria-label="Riproduzione casuale accesa"')
    expect(markup).toContain('title="Disattiva la riproduzione casuale"')
  })

  it('con la scorciatoia la scrive nel tooltip, tra parentesi', () => {
    const markup = renderToStaticMarkup(<PulsanteCasuale acceso={false} azione={() => {}} tasto="Cmd+S" />)
    expect(markup).toContain('title="Attiva la riproduzione casuale (Cmd+S)"')
  })

  it.each([
    [false, true],
    [true, false],
  ] as const)('il clic da acceso=%s chiede attivo=%s', (da, a) => {
    const azione = vi.fn()
    const pulsante = PulsanteCasuale({ acceso: da, azione }) as Pulsante

    pulsante.props.onClick()

    expect(azione).toHaveBeenCalledExactlyOnceWith('casuale', { attivo: a })
  })
})
