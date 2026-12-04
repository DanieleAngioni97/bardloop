import { describe, expect, it } from 'vitest'
import {
  contrasto,
  cssTemaPersonale,
  derivaTema,
  esadecimaleInOklch,
  oklchInEsadecimale,
  type ColoriPersonali,
} from './colori'

const BASE: ColoriPersonali = { fondo: '#12131f', primario: '#4fe3d6', secondario: '#f2b33d' }
const CHIARO: ColoriPersonali = { fondo: '#f6f0e2', primario: '#00423d', secondario: '#6b4500' }

/** Distanza tra due tinte in gradi, da 0 a 180. */
const distanzaTinta = (a: number, b: number) => {
  const d = Math.abs(a - b) % 360
  return d > 180 ? 360 - d : d
}
const canali = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
const luce = (hex: string) => esadecimaleInOklch(hex).l

describe('contrasto', () => {
  it('nero su bianco vale 21, un colore su se stesso 1', () => {
    expect(contrasto('#000000', '#ffffff')).toBeCloseTo(21, 5)
    expect(contrasto('#4fe3d6', '#4fe3d6')).toBeCloseTo(1, 5)
  })

  it('segue la formula WCAG: il grigio #777 su bianco è appena sotto 4,5', () => {
    expect(contrasto('#777777', '#ffffff')).toBeCloseTo(4.48, 2)
    expect(contrasto('#ffffff', '#777777')).toBeCloseTo(4.48, 2)
  })
})

describe('conversione OKLCH', () => {
  it('il rosso puro cade dove lo dà la specifica (L 0,628, C 0,258, tinta 29°)', () => {
    const rosso = esadecimaleInOklch('#ff0000')
    expect(rosso.l).toBeCloseTo(0.628, 3)
    expect(rosso.c).toBeCloseTo(0.2577, 3)
    expect(rosso.h).toBeCloseTo(29.23, 1)
  })

  it('bianco e nero stanno agli estremi della luminosità', () => {
    expect(luce('#ffffff')).toBeCloseTo(1, 4)
    expect(luce('#000000')).toBeCloseTo(0, 4)
  })

  it('andata e ritorno restituisce lo stesso esadecimale', () => {
    for (const hex of ['#12131f', '#4fe3d6', '#f2b33d', '#ff6b81', '#76624a', '#808080', '#f6f0e2']) {
      expect(oklchInEsadecimale(esadecimaleInOklch(hex))).toBe(hex)
    }
  })

  it('un colore fuori dall’sRGB perde saturazione ma tiene luminosità e tinta', () => {
    const hex = oklchInEsadecimale({ l: 0.7, c: 0.4, h: 150 })
    expect(hex).toMatch(/^#[0-9a-f]{6}$/)
    const rientrato = esadecimaleInOklch(hex)
    expect(rientrato.l).toBeCloseTo(0.7, 1)
    expect(distanzaTinta(rientrato.h, 150)).toBeLessThan(5)
  })
})

describe('derivaTema: fondo scuro', () => {
  const { token, avvisi, chiaro } = derivaTema(BASE)

  it('dà tutti i token del contratto, in esadecimale', () => {
    for (const nome of [
      '--notte',
      '--asfalto',
      '--asfalto-alto',
      '--linea',
      '--linea-forte',
      '--onda',
      '--testo',
      '--tenue',
      '--ciano',
      '--ciano-scuro',
      '--ambra',
      '--ambra-scuro',
      '--errore',
    ]) {
      expect(token[nome], nome).toMatch(/^#[0-9a-f]{6}$/)
    }
    expect(chiaro).toBe(false)
  })

  it('il fondo scelto, già nell’intervallo, resta il fondo', () => {
    expect(token['--notte']).toBe('#12131f')
  })

  it('le superfici salgono di luminosità: notte, asfalto, asfalto-alto, linea, linea-forte', () => {
    const l = ['--notte', '--asfalto', '--asfalto-alto', '--linea', '--linea-forte'].map((n) => luce(token[n]))
    expect(l[1] - l[0]).toBeCloseTo(0.04, 2)
    expect(l[2] - l[0]).toBeCloseTo(0.08, 2)
    expect([...l].sort((a, b) => a - b)).toEqual(l)
  })

  it('testo e tenue hanno la tinta del fondo; il testo è quasi bianco', () => {
    const fondo = esadecimaleInOklch(BASE.fondo)
    expect(luce(token['--testo'])).toBeCloseTo(0.94, 1)
    expect(distanzaTinta(esadecimaleInOklch(token['--testo']).h, fondo.h)).toBeLessThan(12)
    expect(luce(token['--tenue'])).toBeCloseTo(0.72, 1)
  })

  it('accenti già leggibili restano quelli scelti', () => {
    expect(token['--ciano']).toBe('#4fe3d6')
    expect(token['--ambra']).toBe('#f2b33d')
  })

  it('il tono scuro dell’accento è il 22% dell’accento nel fondo, in OKLCH', () => {
    const atteso = luce(token['--notte']) + 0.22 * (luce(token['--ciano']) - luce(token['--notte']))
    expect(luce(token['--ciano-scuro'])).toBeCloseTo(atteso, 1)
  })

  it('nessun avviso: ciano e ambra stanno lontani di tinta', () => {
    expect(avvisi).toEqual([])
  })
})

describe('derivaTema: fondo chiaro', () => {
  const { token, chiaro } = derivaTema(CHIARO)

  it('un fondo con L ≥ 0,6 dà un tema chiaro', () => {
    expect(chiaro).toBe(true)
    expect(derivaTema({ ...BASE, fondo: '#999999' }).chiaro).toBe(true)
    expect(derivaTema({ ...BASE, fondo: '#444444' }).chiaro).toBe(false)
  })

  it('il fondo chiaro scelto, già nell’intervallo (L 0,92–0,98), resta il fondo', () => {
    expect(token['--notte']).toBe('#f6f0e2')
  })

  it('le superfici scendono di luminosità, con gli stessi scarti del tema scuro', () => {
    const l = ['--notte', '--asfalto', '--asfalto-alto', '--linea', '--linea-forte'].map((n) => luce(token[n]))
    expect(l[0] - l[1]).toBeCloseTo(0.04, 2)
    expect(l[0] - l[2]).toBeCloseTo(0.08, 2)
    expect([...l].sort((a, b) => b - a)).toEqual(l)
  })

  it('l’ombra è un bruno scuro della tinta del fondo, non nero; nel tema scuro non c’è', () => {
    expect(luce(token['--ombra'])).toBeLessThan(0.35)
    expect(luce(token['--ombra'])).toBeGreaterThan(0.05)
    expect(derivaTema(BASE).token['--ombra']).toBeUndefined()
  })

  it('il testo è scuro e ha la tinta del fondo', () => {
    expect(luce(token['--testo'])).toBeLessThan(0.3)
    expect(distanzaTinta(esadecimaleInOklch(token['--testo']).h, esadecimaleInOklch(CHIARO.fondo).h)).toBeLessThan(15)
  })

  it('il bianco puro è riportato a L 0,98, un grigio chiaro a 0,92', () => {
    expect(luce(derivaTema({ ...BASE, fondo: '#ffffff' }).token['--notte'])).toBeCloseTo(0.98, 2)
    expect(luce(derivaTema({ ...BASE, fondo: '#a0a0a0' }).token['--notte'])).toBeCloseTo(0.92, 2)
  })

  it('gli accenti scuri già leggibili restano quelli scelti, quelli chiari sono scuriti', () => {
    expect(token['--ciano']).toBe('#00423d')
    const { token: t } = derivaTema({ ...CHIARO, primario: '#4fe3d6' })
    expect(t['--ciano']).not.toBe('#4fe3d6')
    expect(luce(t['--ciano'])).toBeLessThan(luce('#4fe3d6'))
  })
})

describe('derivaTema: salvaguardia del contrasto', () => {
  const casi: [string, ColoriPersonali][] = [
    ['base', BASE],
    ['fondo nero', { ...BASE, fondo: '#000000' }],
    ['fondo bianco', { ...BASE, fondo: '#ffffff' }],
    ['accenti scuri', { fondo: '#1c1713', primario: '#101040', secondario: '#400808' }],
    ['accenti quasi neri', { fondo: '#0a0a0a', primario: '#050505', secondario: '#111111' }],
    ['accenti bianchi', { fondo: '#2a221b', primario: '#ffffff', secondario: '#fffff0' }],
    ['fondo colorato', { fondo: '#3a0a5c', primario: '#00a0ff', secondario: '#ff9900' }],
    ['accenti rossi', { fondo: '#101820', primario: '#ff0000', secondario: '#ff2a00' }],
    ['chiaro', CHIARO],
    ['chiaro, accenti chiari', { fondo: '#f4f1e8', primario: '#4fe3d6', secondario: '#f2b33d' }],
    ['chiaro, accenti quasi bianchi', { fondo: '#ffffff', primario: '#ffffff', secondario: '#fafafa' }],
    ['chiaro, accenti rossi', { fondo: '#eef2f7', primario: '#ff0000', secondario: '#ff2a00' }],
    ['chiaro colorato', { fondo: '#f7e0ff', primario: '#00a0ff', secondario: '#ff9900' }],
  ]

  it.each(casi)('%s: accenti ≥ 4,5 su asfalto-alto, linea-forte e onda ≥ 3 su notte', (_nome, colori) => {
    const { token } = derivaTema(colori)
    const alto = token['--asfalto-alto']
    expect(contrasto(token['--ciano'], alto)).toBeGreaterThanOrEqual(4.5)
    expect(contrasto(token['--ambra'], alto)).toBeGreaterThanOrEqual(4.5)
    expect(contrasto(token['--errore'], alto)).toBeGreaterThanOrEqual(4.5)
    expect(contrasto(token['--linea-forte'], token['--notte'])).toBeGreaterThanOrEqual(3)
    expect(contrasto(token['--onda'], token['--notte'])).toBeGreaterThanOrEqual(3)
    expect(contrasto(token['--testo'], token['--notte'])).toBeGreaterThanOrEqual(7)
    expect(contrasto(token['--tenue'], alto)).toBeGreaterThanOrEqual(4.5)
  })

  it.each(casi)('%s: l’accento si legge anche sul suo tono scuro', (_nome, colori) => {
    const { token } = derivaTema(colori)
    expect(contrasto(token['--ciano'], token['--ciano-scuro'])).toBeGreaterThanOrEqual(4.5)
    expect(contrasto(token['--ambra'], token['--ambra-scuro'])).toBeGreaterThanOrEqual(4.5)
  })

  it('un fondo scuro troppo chiaro per l’intervallo scuro ma sotto 0,6 è riportato a L 0,25', () => {
    expect(luce(derivaTema({ ...BASE, fondo: '#555555' }).token['--notte'])).toBeCloseTo(0.25, 2)
  })

  it('un fondo nero sale a L 0,12', () => {
    expect(luce(derivaTema({ ...BASE, fondo: '#000000' }).token['--notte'])).toBeCloseTo(0.12, 2)
  })

  it('un fondo molto saturato perde saturazione (C ≤ 0,05) ma tiene la tinta', () => {
    const { token } = derivaTema({ ...BASE, fondo: '#0000ff' })
    const notte = esadecimaleInOklch(token['--notte'])
    expect(notte.c).toBeLessThanOrEqual(0.053)
    expect(distanzaTinta(notte.h, esadecimaleInOklch('#0000ff').h)).toBeLessThan(6)
  })

  it('un accento scuro è schiarito ma tiene la tinta', () => {
    const scelto = '#101040'
    const { token } = derivaTema({ ...BASE, primario: scelto })
    expect(token['--ciano']).not.toBe(scelto)
    expect(luce(token['--ciano'])).toBeGreaterThan(luce(scelto))
    expect(distanzaTinta(esadecimaleInOklch(token['--ciano']).h, esadecimaleInOklch(scelto).h)).toBeLessThan(8)
  })

  it('un accento identico al fondo scuro resta comunque più chiaro delle superfici', () => {
    const { token } = derivaTema({ fondo: '#101040', primario: '#101040', secondario: '#101040' })
    expect(luce(token['--ciano'])).toBeGreaterThan(luce(token['--asfalto-alto']))
  })
})

describe('derivaTema: errore e avvisi', () => {
  it('con accenti lontani dal rosso l’errore resta rosso-corallo', () => {
    expect(distanzaTinta(esadecimaleInOklch(derivaTema(BASE).token['--errore']).h, 22)).toBeLessThan(20)
  })

  it('se il primario è rosso l’errore si sposta verso il magenta', () => {
    const h = esadecimaleInOklch(derivaTema({ ...BASE, primario: '#ff3b30' }).token['--errore']).h
    expect(h).toBeGreaterThan(325)
    expect(h).toBeLessThan(360)
  })

  it('se il secondario è rosso-arancio l’errore si sposta verso il magenta', () => {
    const h = esadecimaleInOklch(derivaTema({ ...BASE, secondario: '#ff4d2e' }).token['--errore']).h
    expect(h).toBeGreaterThan(325)
  })

  it('primario e secondario a meno di 40° di tinta: avviso', () => {
    const { avvisi } = derivaTema({ ...BASE, primario: '#4fe3d6', secondario: '#3fd08c' })
    expect(avvisi).toHaveLength(1)
    expect(avvisi[0]).toMatch(/tinta/)
  })

  it('un accento senza tinta (grigio) non fa scattare l’avviso', () => {
    expect(derivaTema({ ...BASE, primario: '#cccccc', secondario: '#cfcfcf' }).avvisi).toEqual([])
  })

  it('un fondo grigio dà un\'onda grigia, non beige o rosata', () => {
    for (const fondo of ['#222222', '#2b2b2b', '#eeeeee', '#7a7a7a']) {
      const [r, g, b] = canali(derivaTema({ ...BASE, fondo }).token['--onda'])
      expect(Math.max(r, g, b) - Math.min(r, g, b)).toBeLessThanOrEqual(1)
    }
  })

  it('un fondo con tinta dà un\'onda della stessa tinta', () => {
    const { token } = derivaTema(BASE)
    const fondo = esadecimaleInOklch(token['--notte'])
    expect(distanzaTinta(esadecimaleInOklch(token['--onda']).h, fondo.h)).toBeLessThan(12)
  })

  it('i colori ricavati restano sempre esadecimali validi, anche con ingressi estremi', () => {
    for (const fondo of ['#000000', '#ffffff', '#ff0000', '#00ff00', '#777777']) {
      for (const accento of ['#000000', '#ffffff', '#0000ff', '#ffff00']) {
        const { token } = derivaTema({ fondo, primario: accento, secondario: accento })
        for (const valore of Object.values(token)) {
          expect(valore).toMatch(/^#[0-9a-f]{6}$/)
          expect(canali(valore).every((n) => n >= 0 && n <= 255)).toBe(true)
        }
      }
    }
  })
})

describe('cssTemaPersonale', () => {
  it('scrive color-scheme e i token sotto [data-tema="personale"]', () => {
    const css = cssTemaPersonale({ token: { '--notte': '#12131f', '--ciano': '#4fe3d6' }, chiaro: false, avvisi: [] })
    expect(css).toBe('[data-tema="personale"] {\n  color-scheme: dark;\n  --notte: #12131f;\n  --ciano: #4fe3d6;\n}\n')
  })

  it('un tema chiaro dichiara color-scheme: light e alleggerisce le ombre', () => {
    const css = cssTemaPersonale({ token: {}, chiaro: true, avvisi: [] })
    expect(css).toContain('color-scheme: light;')
    expect(css).toContain('--ombra-forza: 0.45;')
  })

  it('un tema scuro lascia le ombre com’è', () => {
    expect(cssTemaPersonale({ token: {}, chiaro: false, avvisi: [] })).not.toContain('--ombra')
  })
})
