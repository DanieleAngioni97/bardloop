import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { RisultatoFreesound } from '../../api'
import { SchedaSuono } from './SchedaSuono'

const porta: RisultatoFreesound = {
  id: 77,
  nome: 'Old wooden door creak, slow',
  durata_s: 3.8,
  autore: 'InspectorJ',
  tag: ['door', 'creak', 'wood', 'old', 'medieval', 'hinge', 'foley'],
  anteprima: 'https://cdn/77.mp3',
  pagina: 'https://freesound.org/people/InspectorJ/sounds/77/',
  forma_onda: 'https://cdn/77_m.png',
  peso_b: 712_000,
  licenza: 'CC0',
  tipo_file: 'wav',
  descrizione: 'Una vecchia porta di quercia aperta piano.<br />Cigolio lungo dei cardini.',
  voto_medio: 4.6,
  num_voti: 212,
  download: 18304,
  creato: '2019-03-12T10:20:30.123',
  frequenza_hz: 44100,
  canali: 2,
  forma_onda_l: 'https://cdn/77_l.png',
  spettrogramma_l: 'https://cdn/77_s.png',
}

const props = (extra: Partial<Parameters<typeof SchedaSuono>[0]> = {}) => ({
  r: porta,
  gruppo: 'Al bancone',
  previsto: { tipo: 'colpo' as const, nota: 'sotto 10 s' },
  ascolta: false,
  stato: 'libero' as const,
  avanzamento: null,
  errore: null,
  puoAggiungere: true,
  occupato: false,
  onAscolta: vi.fn(),
  onAggiungi: vi.fn(),
  onSimili: vi.fn(),
  ...extra,
})

const html = (extra: Partial<Parameters<typeof SchedaSuono>[0]> = {}) =>
  renderToStaticMarkup(<SchedaSuono {...props(extra)} />)

describe('SchedaSuono', () => {
  it('mostra nome, autore con il link alla pagina Freesound e la data', () => {
    const markup = html()
    expect(markup).toContain('<h3>Old wooden door creak, slow</h3>')
    expect(markup).toContain('href="https://freesound.org/people/InspectorJ/sounds/77/"')
    expect(markup).toContain('rel="noopener noreferrer"')
    expect(markup).toContain('>InspectorJ</a>')
    expect(markup).toContain('12 mar 2019')
  })

  it('«Aggiungi» sta in testa alla scheda, prima della forma d\'onda, e dice dove arriva il suono', () => {
    const markup = html()
    expect(markup).toContain('Aggiungi in «Al bancone»')
    expect(markup.indexOf('Aggiungi in')).toBeLessThan(markup.indexOf('class="onda-immagine"'))
  })

  it('mostra forma d\'onda grande e spettrogramma, con la durata', () => {
    const markup = html()
    expect(markup).toContain('src="https://cdn/77_l.png"')
    expect(markup).toContain('src="https://cdn/77_s.png"')
    expect(markup).toContain('>3,8 s<')
  })

  it('senza la forma d\'onda grande ripiega su quella piccola', () => {
    expect(html({ r: { ...porta, forma_onda_l: null } })).toContain('src="https://cdn/77_m.png"')
  })

  it('mostra licenza, voti, download, file e in cosa diventa il suono', () => {
    const markup = html()
    expect(markup).toContain('CC0')
    expect(markup).toContain('uso libero, senza citare')
    expect(markup).toContain('4,6 su 5')
    expect(markup).toContain('(212)')
    expect(markup).toContain('18.304')
    expect(markup).toContain('WAV, 44,1 kHz, stereo, 712 kB')
    expect(markup).toContain('Colpo')
    expect(markup).toContain('(sotto 10 s)')
  })

  it('mostra tutti i tag, non solo i primi tre', () => {
    const markup = html()
    for (const t of porta.tag) expect(markup).toContain(`>${t}</span>`)
  })

  it('la descrizione perde i tag HTML e tiene gli a capo', () => {
    const markup = html()
    expect(markup).toContain('Una vecchia porta di quercia aperta piano.\nCigolio lungo dei cardini.')
    expect(markup).not.toContain('&lt;br')
  })

  it('una descrizione lunga si ripiega e offre «altro»', () => {
    const lunga = `${'parola '.repeat(80)}FINE`
    const markup = html({ r: { ...porta, descrizione: lunga } })
    expect(markup).toContain('>altro</button>')
    expect(markup).not.toContain('FINE')
  })

  it('un suono senza voti, senza data e senza descrizione non mostra caselle vuote', () => {
    const markup = html({
      r: { ...porta, voto_medio: null, num_voti: null, creato: null, descrizione: null, spettrogramma_l: null },
    })
    expect(markup).not.toContain('Voti')
    expect(markup).not.toContain('caricato il')
    expect(markup).not.toContain('class="descrizione"')
    expect(markup).not.toContain('Spettrogramma')
  })

  it('con l\'anteprima in corso il pulsante dice «Ferma»', () => {
    expect(html({ ascolta: true })).toContain('aria-label="Ferma anteprima"')
    expect(html({ ascolta: false })).toContain('aria-label="Ascolta anteprima"')
  })

  it('un suono già aggiunto non si aggiunge due volte', () => {
    const markup = html({ stato: 'aggiunto' })
    expect(markup).toMatch(/<button[^>]*disabled[^>]*>Aggiunto in «Al bancone»<\/button>/)
  })

  it('durante lo scaricamento dice quanto è arrivato', () => {
    const markup = html({ stato: 'scarica', avanzamento: { arrivati_b: 1_200_000, attesi_b: 2_400_000 } })
    expect(markup).toMatch(/<button[^>]*disabled[^>]*>Scarico…<\/button>/)
    expect(markup).toContain('1,2 MB di 2,4 MB')
  })

  it('se lo scaricamento è fallito dice perché, sotto «Aggiungi», e si può riprovare', () => {
    const markup = html({ errore: 'Freesound ha risposto 500' })
    expect(markup).toContain('role="alert"')
    expect(markup).toContain('Non scaricato: Freesound ha risposto 500')
    expect(markup).not.toMatch(/<button[^>]*disabled[^>]*>Aggiungi in/)
  })

  it('senza accesso a Freesound «Aggiungi» non si può premere e spiega perché', () => {
    const markup = html({ puoAggiungere: false })
    expect(markup).toMatch(/<button[^>]*disabled=""[^>]*title="[^"]*accesso[^"]*"/)
  })

  it('mentre un altro suono si scarica, «Aggiungi» aspetta', () => {
    expect(html({ occupato: true })).toMatch(/<button[^>]*disabled=""[^>]*>Aggiungi in «Al bancone»<\/button>/)
  })
})
