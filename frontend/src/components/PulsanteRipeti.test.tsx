import type { ReactElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { Ripeti } from '../lib/ripeti'
import { PulsanteRipeti } from './PulsanteRipeti'

type Pulsante = ReactElement<{ onClick: () => void }>

const html = (modo: Ripeti) => renderToStaticMarkup(<PulsanteRipeti modo={modo} azione={() => {}} />)

describe('PulsanteRipeti', () => {
  it('spento: non è premuto e dice cosa fa il clic', () => {
    const markup = html('off')
    expect(markup).toContain('aria-pressed="false"')
    expect(markup).toContain('aria-label="Ripetizione spenta"')
    expect(markup).toContain('title="Ripeti la coda"')
  })

  it("coda: premuto, senza il numero uno sull'icona", () => {
    const markup = html('queue')
    expect(markup).toContain('aria-pressed="true"')
    expect(markup).toContain('aria-label="Ripeti la coda"')
    expect(markup).toContain('title="Ripeti il brano"')
    expect(markup).not.toContain('data-uno')
  })

  it("brano: premuto, con il numero uno sull'icona", () => {
    const markup = html('track')
    expect(markup).toContain('aria-pressed="true"')
    expect(markup).toContain('aria-label="Ripeti il brano"')
    expect(markup).toContain('title="Non ripetere"')
    expect(markup).toContain('data-uno')
  })

  it('con la scorciatoia la scrive nel tooltip, tra parentesi', () => {
    const markup = renderToStaticMarkup(<PulsanteRipeti modo="off" azione={() => {}} tasto="Cmd+R" />)
    expect(markup).toContain('title="Ripeti la coda (Cmd+R)"')
  })

  it.each([
    ['off', 'queue'],
    ['queue', 'track'],
    ['track', 'off'],
  ] as const)('il clic da %s chiede %s', (da, a) => {
    const azione = vi.fn()
    const pulsante = PulsanteRipeti({ modo: da, azione }) as Pulsante

    pulsante.props.onClick()

    expect(azione).toHaveBeenCalledExactlyOnceWith('ripeti', { modo: a })
  })
})
