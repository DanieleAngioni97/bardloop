import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { Scena, Suono } from '../../lib/soundboard'
import { MenuSuono, type AzioniMenuSuono } from './MenuSuono'

const suono: Suono = {
  id: 's1',
  nome: 'Monete sul banco',
  tipo: 'colpo',
  gruppo: 'Al bancone',
  varianti: [],
  volume: 1,
  dissolvenza_ms: 0,
}
const scene: Scena[] = [{ id: 'c1', nome: 'Sera tranquilla', suoni: { s1: 1 } }]

const azioni = (): AzioniMenuSuono => ({
  onModifica: vi.fn(),
  onRinomina: vi.fn(),
  onDuplica: vi.fn(),
  onCambiaTasto: vi.fn(),
  onSostituisciFile: vi.fn(),
  onMostraNellIspettore: vi.fn(),
  onElimina: vi.fn(),
  onPassaAModifica: vi.fn(),
  onCambiaTipo: vi.fn(),
  onSpostaIn: vi.fn(),
  onAggiungiAScena: vi.fn(),
})

const html = (extra: Partial<Parameters<typeof MenuSuono>[0]> = {}) =>
  renderToStaticMarkup(
    <MenuSuono
      suono={suono}
      momento="modifica"
      apertura={{ x: 100, y: 120 }}
      onApertura={() => {}}
      gruppi={['Ambiente', 'Al bancone']}
      scene={scene}
      azioni={azioni()}
      sistema="mac"
      {...extra}
    />,
  )

describe('MenuSuono', () => {
  it('chiuso non mostra niente', () => {
    expect(html({ apertura: null })).not.toContain('role="menu"')
  })

  it('aperto ha il nome del suono come titolo e come nome accessibile del menu', () => {
    const m = html()
    expect(m).toContain('role="menu"')
    expect(m).toContain('aria-label="Azioni di «Monete sul banco»"')
    expect(m).toMatch(/class="titolo-menu"[^>]*>Monete sul banco</)
  })

  it('in Modifica ogni azione è una voce di menu, con il suo tasto', () => {
    const m = html()
    for (const voce of ['Rinomina', 'Duplica', 'Cambia tasto…', 'Sostituisci file…', 'Mostra nell&#x27;Ispettore', 'Elimina']) {
      expect(m, voce).toContain(voce)
    }
    expect(m.match(/role="menuitem"/g)?.length).toBe(9) // 6 azioni + 3 sottomenu
    expect(m).toMatch(/class="scorciatoia"[^>]*>Invio</)
    expect(m).toMatch(/class="scorciatoia"[^>]*>⌘D</)
    expect(m).toMatch(/class="scorciatoia"[^>]*>Canc</)
  })

  it('i tasti si scrivono per il sistema', () => {
    expect(html({ sistema: 'altro' })).toMatch(/class="scorciatoia"[^>]*>Ctrl\+D</)
  })

  it('Elimina è segnata come pericolosa', () => {
    expect(html()).toMatch(/class="pericolo"[^>]*>.*?Elimina/)
  })

  it('Tipo, Sposta in e Aggiungi alla scena sono sottomenu chiusi, annunciati come tali', () => {
    const m = html()
    for (const nome of ['Tipo', 'Sposta in', 'Aggiungi alla scena']) {
      expect(m, nome).toMatch(new RegExp(`aria-haspopup="menu"[^>]*aria-expanded="false"[^>]*>(<span[^>]*>)?${nome}`))
    }
    expect(m).not.toContain('menuitemradio')
  })

  it('senza scene «Aggiungi alla scena» è spenta', () => {
    expect(html({ scene: [] })).toMatch(/disabled=""[^>]*>(<span[^>]*>)?Aggiungi alla scena/)
  })

  it('in Suona: Modifica…, Rinomina e Passa a Modifica con ⌘E, e basta', () => {
    const m = html({ momento: 'suona' })
    expect(m.match(/role="menuitem"/g)?.length).toBe(3)
    expect(m).toContain('Modifica…')
    expect(m).toMatch(/class="scorciatoia"[^>]*>⌘E</)
    expect(m).not.toContain('Duplica')
    expect(m).not.toContain('Elimina')
  })

  it('aperto da tastiera non si anima', () => {
    expect(html({ daTastiera: true })).toMatch(/class="menu[^"]*\bda-tastiera\b/)
    expect(html()).not.toContain('da-tastiera')
  })

  it('un nome con simboli HTML si legge com\'è e non si interpreta', () => {
    const m = html({ suono: { ...suono, nome: '<b>Porta</b> & co' } })
    expect(m).toContain('&lt;b&gt;Porta&lt;/b&gt; &amp; co')
    expect(m).not.toContain('<b>Porta')
  })
})
