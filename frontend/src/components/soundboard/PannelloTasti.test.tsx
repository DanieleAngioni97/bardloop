import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import type { Sistema } from '../../lib/scorciatoie'
import { TASTI_RIQUADRI } from '../../lib/soundboard'
import { PannelloTasti } from './PannelloTasti'

const html = (sistema: Sistema = 'mac', extra: Partial<Parameters<typeof PannelloTasti>[0]> = {}) =>
  renderToStaticMarkup(<PannelloTasti onChiudi={() => {}} sistema={sistema} {...extra} />)

/** Il testo visibile, senza tag. */
const testo = (m: string) => m.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').replace(/ ,/g, ',')

describe('PannelloTasti', () => {
  it('è un dialogo modale col titolo «Tasti della soundboard» e un pulsante Chiudi', () => {
    const m = html()
    expect(m).toContain('role="dialog"')
    expect(m).toContain('aria-modal="true"')
    expect(m).toMatch(/aria-labelledby="(\S+)"/)
    const id = /aria-labelledby="([^"]+)"/.exec(m)![1]
    expect(m).toContain(`id="${id}"`)
    expect(m).toMatch(new RegExp(`id="${id}"[^>]*>Tasti della soundboard<`))
    expect(m).toMatch(/aria-label="Chiudi"/)
  })

  it('tre sezioni: Ovunque, In Suona (il clic lancia) e In Modifica (niente suona)', () => {
    const t = testo(html())
    expect(t).toMatch(/Ovunque/)
    expect(t).toMatch(/In Suona il clic lancia/)
    expect(t).toMatch(/In Modifica niente suona/)
  })

  it('Esc sfuma, Maiusc+Esc ferma, Mod+E cambia momento, «?» apre il pannello', () => {
    const m = html('mac')
    expect(m).toContain('<kbd>Esc</kbd>')
    expect(m).toMatch(/<kbd>Maiusc<\/kbd><kbd>Esc<\/kbd>/)
    expect(m).toMatch(/<kbd>⌘<\/kbd><kbd>E<\/kbd>/)
    expect(m).toContain('<kbd>?</kbd>')
    const t = testo(m)
    expect(t).toMatch(/Sfuma tutto/)
    expect(t).toMatch(/Ferma tutto subito/)
    expect(t).toMatch(/Passa da Suona a Modifica/)
  })

  it('su Windows e Linux Mod è Ctrl e Ctrl+Y ripristina; sul Mac non compare', () => {
    expect(html('altro')).toMatch(/<kbd>Ctrl<\/kbd><kbd>D<\/kbd>/)
    expect(html('altro')).toMatch(/<kbd>Ctrl<\/kbd><kbd>Y<\/kbd>/)
    expect(html('mac')).not.toMatch(/<kbd>Y<\/kbd>/)
    expect(html('mac')).toMatch(/<kbd>⌘<\/kbd><kbd>D<\/kbd>/)
  })

  it('il tasto di un riquadro va dal primo all\'ultimo', () => {
    const m = html()
    expect(m).toContain(`<kbd>${TASTI_RIQUADRI[0].toUpperCase()}</kbd>`)
    expect(m).toContain(`<kbd>${TASTI_RIQUADRI[TASTI_RIQUADRI.length - 1].toUpperCase()}</kbd>`)
  })

  it('i gesti sono parole, non tasti; Alt + trascina ha il tasto Alt', () => {
    const m = html('altro')
    expect(m).not.toContain('<kbd>Clic</kbd>')
    expect(m).not.toContain('<kbd>Trascina</kbd>')
    expect(m).toMatch(/<kbd>Alt<\/kbd> \+ trascina/)
    expect(testo(m)).toMatch(/Doppio clic, Invio/)
  })

  it('le frecce stanno in un tasto solo', () => {
    expect(html('altro')).toContain('<kbd>← ↑ → ↓</kbd>')
  })

  it('il piede dice cosa resta al lettore e al sistema, col Mod giusto', () => {
    expect(testo(html('mac'))).toContain('Le frecce da sole e lo spazio restano al lettore. ⌘+C, ⌘+V e ⌘+A restano al sistema.')
    expect(testo(html('altro'))).toContain('Ctrl+C, Ctrl+V e Ctrl+A restano al sistema.')
  })

  it('aperto da tastiera non si anima', () => {
    expect(html('mac', { daTastiera: true })).toMatch(/class="pannello-tasti da-tastiera"/)
    expect(html('mac')).not.toContain('da-tastiera')
  })
})
