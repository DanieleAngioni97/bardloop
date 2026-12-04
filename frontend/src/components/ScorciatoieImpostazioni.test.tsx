import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { GRUPPI_SCORCIATOIE } from '../lib/scorciatoie'
import { ElencoScorciatoie } from './ScorciatoieImpostazioni'

const html = (sistema: 'mac' | 'altro', testo = '', gruppo?: string) =>
  renderToStaticMarkup(<ElencoScorciatoie sistema={sistema} testo={testo} gruppo={gruppo} />)

describe('ElencoScorciatoie', () => {
  it('un titolo per ogni gruppo, con un id a cui scorrere', () => {
    const pagina = html('mac')
    for (const g of GRUPPI_SCORCIATOIE) {
      expect(pagina).toContain(`id="imp-scorciatoie-${g.id}"`)
      expect(pagina).toContain(`>${g.titolo.replace(/&/g, '&amp;')}</h3>`)
    }
  })

  it('i tasti sono kbd, secondo il sistema in uso', () => {
    expect(html('mac')).toContain('<kbd>Cmd</kbd>')
    expect(html('mac')).toContain('<kbd>Option</kbd>')
    expect(html('mac')).not.toContain('<kbd>Alt</kbd>')
    expect(html('altro')).toContain('<kbd>Ctrl</kbd>')
    expect(html('altro')).toContain('<kbd>Alt</kbd>')
    expect(html('altro')).not.toContain('<kbd>Cmd</kbd>')
  })

  it('i gesti del mouse non sono tasti', () => {
    const pagina = html('altro')
    expect(pagina).toContain('<span class="sc-gesto">Doppio clic</span>')
    expect(pagina).not.toContain('<kbd>Doppio clic</kbd>')
  })

  it('le alternative sono separate da «oppure»', () => {
    expect(html('altro', 'ripete')).toContain('oppure')
  })

  it('con una ricerca restano le voci che corrispondono e i gruppi che non sono vuoti', () => {
    const pagina = html('mac', 'salva la scheda')
    expect(pagina).toContain('Salva la scheda')
    expect(pagina).not.toContain('Alza il volume')
    expect(pagina).not.toContain('>Riproduzione</h3>')
    expect(pagina).toContain('>Editor: annulla, ripeti e salva</h3>')
  })

  it('una ricerca senza risultati lo dice', () => {
    expect(html('mac', 'xyzzy')).toContain('Nessuna scorciatoia corrisponde a «xyzzy»')
  })

  it('il gruppo da cui si arriva è segnato', () => {
    const pagina = html('mac', '', 'editor-onda')
    expect(pagina.match(/data-arrivo/g)).toHaveLength(1)
    expect(pagina).toMatch(/id="imp-scorciatoie-editor-onda"[^>]*data-arrivo/)
  })
})
