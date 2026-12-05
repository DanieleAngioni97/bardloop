import { readFileSync } from 'node:fs'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { Soundboard, Suono } from '../../lib/soundboard'
import { GrigliaSoundboard, type PropsGriglia } from './GrigliaSoundboard'

const suono = (id: string, gruppo: string, extra: Partial<Suono> = {}): Suono => ({
  id,
  nome: `Suono ${id}`,
  tipo: 'colpo',
  gruppo,
  varianti: [{ file: `${id}.wav`, durata_s: 1 }],
  volume: 0.8,
  dissolvenza_ms: 0,
  tasto: null,
  ...extra,
})

const tavola = (suoni: Suono[], gruppi = ['Uno', 'Due']): Soundboard => ({
  id: 'sb',
  nome: 'Prova',
  ambientazione: null,
  gruppi,
  suoni,
  scene: [],
  ducking: true,
})

function disegna(board: Soundboard, extra: Partial<PropsGriglia> = {}): string {
  return renderToStaticMarkup(
    <GrigliaSoundboard
      board={board}
      modifica={false}
      selezionato={null}
      stato={null}
      file={{}}
      onSeleziona={vi.fn()}
      onAggiorna={vi.fn()}
      onAggiungiFile={vi.fn()}
      onVarianteAggiunta={vi.fn()}
      onPremi={vi.fn()}
      onVolume={vi.fn()}
      {...extra}
    />,
  )
}

const conta = (html: string, cerca: RegExp) => (html.match(cerca) ?? []).length

const tre = tavola([suono('a', 'Uno', { tasto: '1' }), suono('b', 'Uno', { tasto: '2' }), suono('c', 'Uno', { tasto: '3' })])
const files = { 'a.wav': 'pronto', 'b.wav': 'pronto', 'c.wav': 'pronto' } as const

describe('griglia della soundboard: celle', () => {
  it('in Modifica completa la riga con celle vuote, la prima è «+ Aggiungi suoni»', () => {
    const html = disegna({ ...tre, gruppi: ['Uno'] }, { modifica: true, file: files })
    expect(conta(html, /class="cella-vuota/g)).toBe(2)
    expect(html).toMatch(/<button[^>]*class="cella-vuota aggiungi"[^>]*>.*\+ Aggiungi suoni/)
    expect(conta(html, /class="cella-vuota aggiungi"/g)).toBe(1)
  })

  it('una riga piena in Modifica ha comunque una cella per aggiungere', () => {
    const cinque = tavola(['a', 'b', 'c', 'd', 'e'].map((i) => suono(i, 'Uno')), ['Uno'])
    const html = disegna(cinque, { modifica: true })
    expect(conta(html, /class="cella-vuota/g)).toBe(1)
    expect(html).toContain('+ Aggiungi suoni')
  })

  it('in Suona non ci sono celle vuote', () => {
    const html = disegna(tre, { file: files })
    expect(html).not.toContain('cella-vuota')
    expect(html).not.toContain('Aggiungi suoni')
  })

  it('ogni gruppo ha la sua intestazione e la sua cella, anche se vuoto in Modifica', () => {
    const html = disegna(tre, { modifica: true })
    expect(html).toContain('<h2>Uno</h2>')
    expect(html).toContain('<h2>Due</h2>')
    expect(html).toContain('3 suoni')
    expect(html).toContain('0 suoni')
    expect(conta(html, /data-vuota="Due"/g)).toBe(1)
  })

  it('in Suona un gruppo vuoto non si vede, e un suono si dice al singolare', () => {
    const html = disegna(tavola([suono('a', 'Uno')]))
    expect(html).not.toContain('<h2>Due</h2>')
    expect(html).toContain('1 suono<')
  })
})

describe('griglia della soundboard: gruppi a mano', () => {
  const gruppi = { onAvviaRinomina: vi.fn(), onFineRinomina: vi.fn(), onEliminaGruppo: vi.fn(), onNuovoGruppo: vi.fn() }

  it('in Modifica il nome del gruppo si rinomina con un doppio clic, e c\'è «+ Nuovo gruppo»', () => {
    const html = disegna(tre, { modifica: true, ...gruppi })
    expect(html).toContain('<h2 title="Doppio clic per rinominare">Uno</h2>')
    expect(html).toMatch(/<button[^>]*class="nuovo-gruppo"[^>]*>\+ Nuovo gruppo<\/button>/)
  })

  it('in Suona niente rinomina, niente eliminazione, niente nuovo gruppo', () => {
    const html = disegna(tre, { ...gruppi, file: files })
    expect(html).toContain('<h2>Uno</h2>')
    expect(html).not.toContain('Nuovo gruppo')
    expect(html).not.toContain('Elimina il gruppo')
  })

  it('ogni gruppo si elimina con la sua ×, ma l\'ultimo rimasto no', () => {
    const html = disegna(tre, { modifica: true, ...gruppi })
    expect(html).toContain('aria-label="Elimina il gruppo Uno"')
    expect(html).toContain('aria-label="Elimina il gruppo Due"')
    const uno = disegna({ ...tre, gruppi: ['Uno'] }, { modifica: true, ...gruppi })
    expect(uno).not.toContain('Elimina il gruppo')
  })

  it('il gruppo in rinomina mostra un campo col suo nome al posto del titolo', () => {
    const html = disegna(tre, { modifica: true, gruppoInRinomina: 'Uno', ...gruppi })
    expect(html).toMatch(/<input[^>]*aria-label="Nome del gruppo"[^>]*value="Uno"|<input[^>]*value="Uno"[^>]*aria-label="Nome del gruppo"/)
    expect(html).not.toContain('<h2 title="Doppio clic per rinominare">Uno</h2>')
    expect(html).toContain('<h2 title="Doppio clic per rinominare">Due</h2>')
  })

  it('una richiesta di rinomina da fuori (Invio, menu) mette il nome del riquadro in un campo', () => {
    const html = disegna(tre, { modifica: true, file: files, richiestaRinomina: { id: 'b', n: 1 } })
    expect(html).toMatch(/<input[^>]*value="Suono b"/)
    expect(conta(html, /class="riquadro-nome-campo/g)).toBe(1)
    expect(disegna(tre, { file: files, richiestaRinomina: { id: 'b', n: 1 } })).not.toContain('riquadro-nome-campo')
  })

  it('senza i callback dei gruppi la griglia resta com\'era', () => {
    const html = disegna(tre, { modifica: true })
    expect(html).not.toContain('Nuovo gruppo')
    expect(html).not.toContain('Elimina il gruppo')
  })
})

describe('griglia della soundboard: riquadri', () => {
  it('ogni riquadro si raggiunge con Tab, ha ruolo e nome, e mostra il suo tasto', () => {
    const html = disegna(tre, { file: files })
    expect(conta(html, /role="button" tabindex="0"/g)).toBe(3)
    expect(html).toContain('aria-label="Suono b, colpo, tasto 2"')
    expect(html).toMatch(/<kbd>3<\/kbd>/)
  })

  it('il tasto è quello del suono, non la sua posizione; senza tasto niente badge', () => {
    const t = tavola([suono('a', 'Uno', { tasto: 'q' }), suono('b', 'Uno', { tasto: null }), suono('c', 'Uno', { tasto: 'w' })])
    const html = disegna({ ...t, suoni: [t.suoni[2], t.suoni[0], t.suoni[1]] }, { file: files })
    expect(html).toContain('aria-label="Suono a, colpo, tasto Q"')
    expect(html).toContain('aria-label="Suono c, colpo, tasto W"')
    expect(html).toContain('aria-label="Suono b, colpo"')
    expect(conta(html, /<kbd>/g)).toBe(2)
  })

  it('in Modifica la maniglia di presa c\'è e il volume è una barra ferma; in Suona il volume si muove', () => {
    const modifica = disegna(tre, { modifica: true, file: files })
    expect(conta(modifica, /riquadro-presa/g)).toBe(3)
    expect(modifica).not.toContain('type="range"')
    const suona = disegna(tre, { file: files })
    expect(suona).not.toContain('riquadro-presa')
    expect(conta(suona, /type="range"/g)).toBe(3)
  })

  it('il riquadro scelto è segnato solo in Modifica', () => {
    expect(disegna(tre, { modifica: true, selezionato: 'b', file: files })).toMatch(/riquadro [^"]*selezionato/)
    expect(disegna(tre, { selezionato: 'b', file: files })).not.toContain('selezionato')
  })

  it('la griglia dice in che momento è', () => {
    expect(disegna(tre, { modifica: true })).toContain('in-modifica')
    expect(disegna(tre)).toContain('in-suona')
  })
})

describe('riquadri della stessa altezza', () => {
  const css = readFileSync(new URL('../../index.css', import.meta.url), 'utf8')
  const regola = (selettore: string) => {
    const i = css.indexOf(`\n${selettore} {`)
    return i < 0 ? '' : css.slice(i, css.indexOf('}', i))
  }

  it('il riquadro ha un\'altezza fissa, anche con icona o immagine', () => {
    expect(regola('.riquadro')).toMatch(/\n\s+height: 7\.5rem;/)
    expect(regola('.riquadro')).not.toMatch(/min-height/)
  })

  it('la griglia ha cinque colonne fisse', () => {
    expect(regola('.griglia-suoni')).toMatch(/grid-template-columns: repeat\(5, minmax\(0, 1fr\)\)/)
  })
})
