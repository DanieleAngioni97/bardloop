import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import type { Soundboard, Suono } from '../../lib/soundboard'
import { AvvisoNomeDoppio } from './AvvisoNomeDoppio'
import { MiniaturaSoundboard } from './MiniaturaSoundboard'

const suono = (id: string, extra: Partial<Suono> = {}): Suono => ({
  id,
  nome: id,
  tipo: 'colpo',
  gruppo: 'A',
  varianti: [{ file: `${id}.wav`, durata_s: 1 }],
  volume: 1,
  dissolvenza_ms: 0,
  ...extra,
})

const tavola = (suoni: Suono[]): Soundboard => ({
  id: 't',
  nome: 'Taverna',
  ambientazione: null,
  gruppi: ['A'],
  suoni,
  scene: [],
  ducking: false,
})

describe('MiniaturaSoundboard', () => {
  it('ha nove celle: i suoni col loro colore, le altre vuote', () => {
    const html = renderToStaticMarkup(
      <MiniaturaSoundboard tavola={tavola([suono('a', { colore: 'rosso' }), suono('b', { colore: 'blu' }), suono('c')])} />,
    )
    expect(html.match(/class="cella/g)).toHaveLength(9)
    expect(html.match(/cella vuota/g)).toHaveLength(6)
    expect(html).toContain('--suono:var(--suono-rosso)')
    expect(html).toContain('--suono:var(--suono-blu)')
    expect(html.match(/colorata/g)).toHaveLength(2)
  })

  it('mostra l icona del suono come maschera', () => {
    const html = renderToStaticMarkup(<MiniaturaSoundboard tavola={tavola([suono('a', { icona: 'anvil-impact' })])} />)
    expect(html).toContain('maschera-icona')
  })

  it('due soundboard diverse non hanno la stessa miniatura', () => {
    const una = renderToStaticMarkup(<MiniaturaSoundboard tavola={tavola([suono('a', { colore: 'rosso' })])} />)
    const altra = renderToStaticMarkup(<MiniaturaSoundboard tavola={tavola([suono('a', { colore: 'verde' })])} />)
    expect(una).not.toBe(altra)
  })

  it('segna la soundboard che suona', () => {
    expect(renderToStaticMarkup(<MiniaturaSoundboard tavola={tavola([])} suona />)).toContain('suona')
  })
})

describe('AvvisoNomeDoppio', () => {
  const tavole = [tavola([]), { ...tavola([]), id: 'u', nome: 'Taverna 2' }]

  it('non dice niente se il nome è libero', () => {
    expect(renderToStaticMarkup(<AvvisoNomeDoppio nome="Foresta" tavole={tavole} onProponi={() => {}} />)).toBe('')
  })

  it('avvisa del nome già usato e propone il primo numero libero', () => {
    const html = renderToStaticMarkup(<AvvisoNomeDoppio nome="Taverna" tavole={tavole} onProponi={() => {}} />)
    expect(html).toContain('Esiste già una soundboard con questo nome')
    expect(html).toContain('Taverna 3')
  })

  it('l avviso non blocca: è una nota (role status), non un errore del campo', () => {
    const html = renderToStaticMarkup(<AvvisoNomeDoppio nome="Taverna" tavole={tavole} onProponi={() => {}} />)
    expect(html).toContain('role="status"')
  })
})
