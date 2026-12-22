import { describe, expect, it } from 'vitest'
import { annulla, corrente, fai, inizia } from './cronologia'
import type { Scheda, SezioneScheda } from './editor'
import { nomiStandard, rinominaStandard } from './nomi-sezioni'

const sezione = (nome: string, inizio_s: number, extra: Partial<SezioneScheda> = {}): SezioneScheda => ({
  nome,
  inizio_s,
  pre_s: null,
  a_fine: 'loop',
  ...extra,
})

const scheda = (sezioni: SezioneScheda[]): Scheda => ({
  versione_formato: 1,
  file: 'a.mp3',
  titolo: 'A',
  durata_s: 100,
  fine_s: 100,
  griglia: null,
  dissolvenze_ms: { salto: 1000, loop: 30 },
  sezioni,
})

describe('nomiStandard', () => {
  it('una sezione sola è INTRO', () => expect(nomiStandard(1)).toEqual(['INTRO']))
  it('dopo INTRO vengono A, B, C…', () => expect(nomiStandard(4)).toEqual(['INTRO', 'A', 'B', 'C']))
  it('nessuna sezione, nessun nome', () => expect(nomiStandard(0)).toEqual([]))
  it('dopo Z viene AA, poi AB', () => {
    const nomi = nomiStandard(1 + 26 + 3)
    expect(nomi[26]).toBe('Z')
    expect(nomi.slice(27)).toEqual(['AA', 'AB', 'AC'])
  })
  it('dopo AZ viene BA', () => {
    const nomi = nomiStandard(1 + 26 + 26 + 1)
    expect(nomi.slice(-2)).toEqual(['AZ', 'BA'])
  })
})

describe('rinominaStandard', () => {
  it('rinomina tutte le sezioni in ordine di inizio e lascia il resto', () => {
    const prima = scheda([
      sezione('Verso', 0, { a_fine: 'prosegui' }),
      sezione('Ponte', 20, { pre_s: 18, giro_battute: 2 }),
      sezione('Finale', 50, { dissolvenza_ms: 0 }),
    ])
    const dopo = rinominaStandard(prima)
    expect(dopo.sezioni.map((s) => s.nome)).toEqual(['INTRO', 'A', 'B'])
    expect(dopo.sezioni.map((s) => ({ ...s, nome: '' }))).toEqual(prima.sezioni.map((s) => ({ ...s, nome: '' })))
    expect(dopo.fine_s).toBe(prima.fine_s)
    expect(prima.sezioni[0].nome).toBe('Verso')
  })

  it('una sezione sola diventa INTRO', () => {
    expect(rinominaStandard(scheda([sezione('Verso', 0)])).sezioni.map((s) => s.nome)).toEqual(['INTRO'])
  })

  it('se i nomi sono già quelli restituisce la stessa scheda, così non sporca la cronologia', () => {
    const gia = scheda([sezione('INTRO', 0), sezione('A', 10), sezione('B', 20)])
    expect(rinominaStandard(gia)).toBe(gia)
  })

  it('i nomi sono tutti diversi e mai END (riservato alla fine del brano)', () => {
    const nomi = rinominaStandard(scheda([sezione('x', 0), sezione('y', 10), sezione('z', 20)])).sezioni.map((s) => s.nome)
    expect(new Set(nomi).size).toBe(nomi.length)
    expect(nomi).not.toContain('END')
  })

  it('si annulla con la cronologia, con la sua etichetta nel registro', () => {
    const prima = scheda([sezione('Verso', 0), sezione('Ponte', 20)])
    const c = fai(inizia(prima), rinominaStandard(prima), 'Sezioni rinominate')
    expect(c.voci[c.indice].etichetta).toBe('Sezioni rinominate')
    expect(corrente(c).sezioni.map((s) => s.nome)).toEqual(['INTRO', 'A'])
    expect(corrente(annulla(c)).sezioni.map((s) => s.nome)).toEqual(['Verso', 'Ponte'])
  })
})
