import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { GuidaTempo } from './GuidaTempo'
import { ricetteTempo } from '../lib/guida-tempo'

describe('GuidaTempo', () => {
  it('una riga per ricetta, col titolo e il testo', () => {
    const html = renderToStaticMarkup(<GuidaTempo sistema="mac" />)
    const ricette = ricetteTempo('mac')
    expect(html.match(/<li/g)).toHaveLength(ricette.length)
    for (const r of ricette) expect(html).toContain(r.titolo.replace("'", '&#x27;'))
    expect(html).toContain('Rampa')
  })

  it('è una regione con nome, non un dialogo: non prende il fuoco e non si chiude con Esc', () => {
    const html = renderToStaticMarkup(<GuidaTempo sistema="mac" />)
    expect(html).toMatch(/<div[^>]*role="region"[^>]*aria-label="Guida al tempo"/)
    expect(html).not.toContain('role="dialog"')
  })

  it('i tasti sono mostrati come tasti, col nome del sistema', () => {
    expect(renderToStaticMarkup(<GuidaTempo sistema="altro" />)).toContain('<kbd>T</kbd>')
    expect(renderToStaticMarkup(<GuidaTempo sistema="altro" />)).toContain('<kbd>Canc</kbd>')
  })
})
