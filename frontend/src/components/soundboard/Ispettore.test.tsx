import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { Soundboard, Suono } from '../../lib/soundboard'
import { Ispettore } from './Ispettore'
import { IspettoreSoundboard } from './IspettoreSoundboard'

const suono: Suono = {
  id: 's1',
  nome: 'Boccali che brindano',
  tipo: 'colpo',
  gruppo: 'Al bancone',
  varianti: [
    { file: 'brindisi_1.wav', durata_s: 2 },
    { file: 'brindisi_2.wav', durata_s: 3 },
  ],
  volume: 0.8,
  dissolvenza_ms: 0,
  colore: 'giallo',
}

const funzioni = () => ({
  onCambia: vi.fn(),
  onSposta: vi.fn(),
  onAggiungiFile: vi.fn(),
  onImmagine: vi.fn(),
  onAscolta: vi.fn(),
  onScambiaTasti: vi.fn(),
  onLasciaTasti: vi.fn(),
  onRiordinaTasti: vi.fn(),
  onDuplica: vi.fn(),
  onElimina: vi.fn(),
  onChiudi: vi.fn(),
})

const html = (extra: Partial<Parameters<typeof Ispettore>[0]> = {}) =>
  renderToStaticMarkup(
    <Ispettore
      suono={suono}
      gruppi={['Ambiente', 'Al bancone']}
      tasto="5"
      ritocco={false}
      salvato={false}
      ascolto={false}
      conflitto={null}
      {...funzioni()}
      {...extra}
    />,
  )

describe('Ispettore del suono', () => {
  it('ha i campi nell’ordine del mockup, con l’aspetto richiudibile in fondo', () => {
    const m = html()
    const posizioni = ['Nome', 'Tipo', 'Volume', 'Tasto', 'Gruppo', 'Varianti e file', 'Aspetto'].map((c) => m.indexOf(c))
    expect(posizioni.every((p) => p >= 0)).toBe(true)
    expect([...posizioni].sort((a, b) => a - b)).toEqual(posizioni)
    expect(m).toMatch(/<details[^>]*class="aspetto"/)
    expect(m).not.toMatch(/<details[^>]*open/)
    expect(m.indexOf('Duplica')).toBeGreaterThan(m.indexOf('Aspetto'))
    expect(m).toContain('Elimina')
  })

  it('l’intestazione ha il nome, il colore e il tasto del suono', () => {
    const m = html()
    expect(m).toContain('<h3>Boccali che brindano</h3>')
    expect(m).toContain('class="isp-colore colorato"')
    expect(m).toContain('<kbd>5</kbd>')
    expect(m).toContain('Colpo in «Al bancone»')
  })

  it('dopo una modifica l’intestazione dice «Salvato»', () => {
    expect(html({ salvato: true })).toContain('Salvato')
    expect(html()).not.toContain('Salvato')
  })

  it('il tasto si cambia con un clic e il tasto nuovo', () => {
    expect(html()).toContain('Clic, poi premi il tasto nuovo')
    expect(html({ ascolto: true })).toContain('Premi il tasto nuovo, Esc per annullare')
  })

  it('un tasto occupato propone lo scambio', () => {
    const altro: Suono = { ...suono, id: 's2', nome: 'Porta che cigola' }
    const m = html({ conflitto: { tasto: '6', con: altro } })
    expect(m).toContain('è già di «Porta che cigola»')
    expect(m).toContain('Scambia i tasti')
    expect(m).toContain('Lascia com&#x27;è')
  })

  it('senza tasto lo dice', () => {
    expect(html({ tasto: undefined })).toContain('<kbd>–</kbd>')
  })

  it('in Suona è un ritocco veloce: lo dice, e i suoni accesi continuano', () => {
    expect(html({ ritocco: true })).toContain('Ritocco in Suona: i suoni accesi continuano.')
    expect(html()).not.toContain('Ritocco in Suona')
  })

  it('un suono sparso ha anche l’intervallo; un colpo non ha la dissolvenza', () => {
    expect(html({ suono: { ...suono, tipo: 'sparso', intervallo_s: [10, 30] } })).toContain('Torna ogni')
    expect(html()).not.toContain('Dissolvenza')
    expect(html({ suono: { ...suono, tipo: 'loop', dissolvenza_ms: 2000 } })).toContain('Dissolvenza')
  })

  it('le varianti si elencano e una sola non si può togliere', () => {
    const m = html()
    expect(m).toContain('brindisi_1.wav')
    expect(m).toContain('Togli brindisi_1.wav')
    expect(html({ suono: { ...suono, varianti: [suono.varianti[0]] } })).not.toContain('Togli brindisi_1.wav')
  })
})

describe('IspettoreSoundboard', () => {
  const tavola: Soundboard = {
    id: 't',
    nome: 'Taverna del Drago',
    ambientazione: 'Fantasy',
    gruppi: ['Ambiente'],
    suoni: [],
    scene: [],
    ducking: true,
  }
  const m = renderToStaticMarkup(
    <IspettoreSoundboard tavola={tavola} ambientazioni={['Fantasy']} salvato={false} onCambia={vi.fn()} onRiordinaTasti={vi.fn()} onElimina={vi.fn()} />,
  )

  it('senza un suono scelto mostra le impostazioni della soundboard', () => {
    expect(m).toContain('Nessun suono selezionato')
    expect(m).toContain('value="Taverna del Drago"')
    expect(m).toContain('value="Fantasy"')
    expect(m).toContain('Riordina i tasti come la griglia')
    expect(m).toContain('Elimina la soundboard')
  })
})
