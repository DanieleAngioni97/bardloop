import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { Scheda } from '../lib/editor'
import type { Griglia } from '../lib/tempo'
import { Waveform } from './Waveform'

// le preferenze leggono il localStorage del browser quando il modulo si carica: qui non c'è
vi.mock('../lib/preferenze', () => ({ preferenze: { leggi: () => null, scrivi: () => {} } }))

const griglia: Griglia = {
  prima_battuta_s: 0,
  marcatori: [
    { battuta: 0, bpm: 120, battiti: 4, graduale: false },
    { battuta: 4, bpm: 90, battiti: 4, graduale: false },
    { battuta: 8, bpm: 100, battiti: 4, graduale: false },
  ],
}

const scheda: Scheda = {
  versione_formato: 2,
  file: 'a.mp3',
  titolo: 'A',
  durata_s: 60,
  fine_s: 60,
  griglia,
  dissolvenze_ms: { salto: 1000, loop: 30 },
  sezioni: [{ nome: 'INTRO', inizio_s: 0, pre_s: null, a_fine: 'loop' }],
}

const html = (extra: Partial<Parameters<typeof Waveform>[0]> = {}) =>
  renderToStaticMarkup(
    <Waveform
      picchi={[0.5, 0.5]}
      puntiAlSecondo={1}
      scheda={scheda}
      pixelAlSecondo={20}
      cursore={0}
      testina={null}
      selezionata={null}
      suona={null}
      vaiA={null}
      onCursore={vi.fn()}
      onDoppioClic={vi.fn()}
      onSeleziona={vi.fn()}
      onSposta={vi.fn()}
      onPre={vi.fn()}
      onPrendiGriglia={vi.fn()}
      onSpostaGriglia={vi.fn()}
      onSpostaBattuta={vi.fn()}
      onTogliMarcatore={vi.fn()}
      tratto={null}
      onTratto={vi.fn()}
      onEstendiTratto={vi.fn()}
      sospetti={[]}
      onSospetto={vi.fn()}
      marcatoreScelto={null}
      marcatoreSelezionato={null}
      onScegliMarcatore={vi.fn()}
      rinominando={null}
      onAvviaRinomina={vi.fn()}
      onRinomina={vi.fn()}
      onFineRinomina={vi.fn()}
      {...extra}
    />,
  )

/** I rombi, in ordine di battuta, con la loro classe e lo stato premuto. */
const rombi = (markup: string) =>
  [...markup.matchAll(/<span[^>]*class="ancora([^"]*)"[^>]*aria-pressed="(true|false)"[^>]*aria-label="Marcatore di tempo alla battuta (\d+)"/g)].map(
    (m) => ({ battuta: Number(m[3]), classi: m[1].trim().split(/\s+/).filter(Boolean), premuto: m[2] === 'true' }),
  )

describe('lo swipe a due dita', () => {
  it("non cambia pagina sopra l'onda, anche quando l'onda non può scorrere", () => {
    expect(html()).toMatch(/<div class="onda-scorri"[^>]*data-senza-swipe/)
  })
})

describe('i rombi dei marcatori di tempo', () => {
  it('sono tre, uno per marcatore, nessuno selezionato di partenza', () => {
    expect(rombi(html()).map((r) => [r.battuta, r.premuto])).toEqual([
      [0, false],
      [4, false],
      [8, false],
    ])
  })

  it('quello selezionato si vede: classe «selezionato» e stato premuto, gli altri no', () => {
    const r = rombi(html({ marcatoreSelezionato: 4 }))
    expect(r.find((x) => x.battuta === 4)).toMatchObject({ classi: ['selezionato'], premuto: true })
    expect(r.filter((x) => x.battuta !== 4).every((x) => !x.classi.includes('selezionato') && !x.premuto)).toBe(true)
  })

  it('si raggiungono da tastiera, uno per uno, con il loro numero di battuta', () => {
    const schede = [...html().matchAll(/<span[^>]*class="ancora( [^"]*)?"[^>]*>/g)].map((m) => m[0])
    expect(schede).toHaveLength(3)
    for (const tag of schede) expect(tag).toContain('tabindex="0"')
    expect(schede.map((t) => /data-rombo="(\d+)"/.exec(t)?.[1])).toEqual(['0', '4', '8'])
  })

  it('il marcatore del pannello e quello selezionato sono due evidenziazioni diverse', () => {
    const r = rombi(html({ marcatoreScelto: 8, marcatoreSelezionato: 4 }))
    expect(r.find((x) => x.battuta === 8)?.classi).toEqual(['scelto'])
    expect(r.find((x) => x.battuta === 4)?.classi).toEqual(['selezionato'])
  })
})
