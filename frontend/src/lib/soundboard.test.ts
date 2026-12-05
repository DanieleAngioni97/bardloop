import { describe, expect, it } from 'vitest'
import {
  daVista,
  suonoDaVariante,
  INTERVALLO_SPARSO,
  disponibilita,
  STATO_VUOTO,
  suoniInOrdine,
  tastiPerSuoni,
  tipoDaDurata,
  type Soundboard,
  type Suono,
  type VistaSoundboard,
} from './soundboard'
const suono = (id: string, tipo: Suono['tipo'], durate = [2]): Suono => ({
  id,
  nome: id,
  tipo,
  gruppo: 'Prova',
  varianti: durate.map((d, i) => ({ file: `${id}-${i}.wav`, durata_s: d })),
  volume: 0.8,
  dissolvenza_ms: 1500,
})

const tavola = (suoni: Suono[], ducking = false): Soundboard => ({
  id: 'prova',
  nome: 'Prova',
  ambientazione: null,
  gruppi: ['Prova'],
  suoni,
  scene: [],
  ducking,
})

describe('tastiPerSuoni', () => {
  it('dà ai suoni i tasti nell\'ordine della tastiera, riga per riga', () => {
    const suoni = Array.from({ length: 12 }, (_, i) => suono(`s${i}`, 'colpo'))
    const tasti = tastiPerSuoni(suoni)
    expect(tasti.get('s0')).toBe('1')
    expect(tasti.get('s9')).toBe('0')
    expect(tasti.get('s10')).toBe('q')
    expect(tasti.get('s11')).toBe('w')
  })

  it('salta i tasti del lettore (S, N, M): su un riquadro farebbero due cose', () => {
    const suoni = Array.from({ length: 33 }, (_, i) => suono(`s${i}`, 'colpo'))
    const tasti = tastiPerSuoni(suoni)
    const dati = suoni.map((s) => tasti.get(s.id))
    expect(dati).not.toContain('s')
    expect(dati).not.toContain('n')
    expect(dati).not.toContain('m')
    // dopo la a viene la d (la s è saltata); l'ultima riga finisce alla b (n e m sono saltate)
    expect(tasti.get('s20')).toBe('a')
    expect(tasti.get('s21')).toBe('d')
    expect(tasti.get('s32')).toBe('b')
  })

  it('oltre l\'ultima riga della tastiera i suoni restano senza tasto', () => {
    const suoni = Array.from({ length: 40 }, (_, i) => suono(`s${i}`, 'colpo'))
    const tasti = tastiPerSuoni(suoni)
    expect(tasti.get('s32')).toBe('b')
    expect(tasti.has('s33')).toBe(false)
  })
})

describe('suoniInOrdine', () => {
  it('mette i suoni nell\'ordine dei gruppi, come appaiono nella griglia', () => {
    const a = { ...suono('a', 'loop'), gruppo: 'Colpi' }
    const b = { ...suono('b', 'loop'), gruppo: 'Ambienti' }
    const c = { ...suono('c', 'loop'), gruppo: 'Colpi' }
    const t = { ...tavola([a, b, c]), gruppi: ['Ambienti', 'Colpi'] }
    expect(suoniInOrdine(t).map((s) => s.id)).toEqual(['b', 'a', 'c'])
  })
})

describe('tipoDaDurata', () => {
  it('un file corto è un colpo, uno lungo un loop', () => {
    expect(tipoDaDurata(1.2)).toBe('colpo')
    expect(tipoDaDurata(9.99)).toBe('colpo')
    expect(tipoDaDurata(10)).toBe('loop')
    // la soglia scelta nelle Impostazioni
    expect(tipoDaDurata(5, 4)).toBe('loop')
    expect(tipoDaDurata(5, 6)).toBe('colpo')
  })
})

describe('daVista', () => {
  const vista: VistaSoundboard = {
    attiva: 'prova',
    accesi: ['pioggia'],
    colpi: [{ suono: 'sparo', variante: 1, inizio_ms: 1000, durata_ms: 500 }],
    scena: 'calma',
    volume: 0.8,
    volumi: { pioggia: 0.5 },
    musica_abbassata: true,
    sfuma_fino_ms: 0,
    file: { 'sparo.wav': 'pronto' },
  }

  it('porta lo stato del server nella forma dei riquadri: i colpi hanno inizio e fine', () => {
    expect(daVista(vista)).toEqual({
      accesi: ['pioggia'],
      colpi: [{ suono: 'sparo', variante: 1, inizio_ms: 1000, fine_ms: 1500 }],
      volumi: { pioggia: 0.5 },
      scena: 'calma',
    })
  })

  it('senza stato dal server la soundboard è spenta', () => {
    expect(daVista(undefined)).toEqual(STATO_VUOTO)
  })
})

describe('disponibilita', () => {
  const s = suono('sparo', 'colpo', [1, 1])
  it('un suono è pronto se almeno una variante è caricata', () => {
    expect(disponibilita(s, { 'sparo-0.wav': 'errore', 'sparo-1.wav': 'pronto' })).toBe('pronto')
  })
  it('manca se tutte le varianti sono in errore', () => {
    expect(disponibilita(s, { 'sparo-0.wav': 'errore', 'sparo-1.wav': 'errore' })).toBe('errore')
  })
  it('altrimenti si sta caricando, anche se il server non lo ha ancora chiesto', () => {
    expect(disponibilita(s, { 'sparo-0.wav': 'errore' })).toBe('caricamento')
  })
})

describe('suonoDaVariante', () => {
  it('dal file: nome leggibile, tipo dalla durata, dissolvenza solo per loop e sparsi', () => {
    const colpo = suonoDaVariante({ file: 'porta_che-sbatte.wav', durata_s: 1.2 }, 'Colpi')
    expect(colpo).toMatchObject({ nome: 'Porta che sbatte', tipo: 'colpo', gruppo: 'Colpi', dissolvenza_ms: 0 })
    const loop = suonoDaVariante({ file: 'pioggia.wav', durata_s: 40 }, 'Ambienti')
    expect(loop).toMatchObject({ tipo: 'loop', dissolvenza_ms: 2000, volume: 0.8 })
  })

  it('il tipo scelto vince sulla durata; uno sparso ha un intervallo e tiene la fonte', () => {
    const fonte = { autore: 'rainmaker', pagina: 'https://freesound.org/s/1/', licenza: 'CC0' }
    const s = suonoDaVariante({ file: 'Corvo.wav', durata_s: 2, fonte }, 'Fuori', 'sparso')
    expect(s.tipo).toBe('sparso')
    expect(s.intervallo_s).toEqual(INTERVALLO_SPARSO)
    expect(s.varianti[0].fonte).toEqual(fonte)
  })
})
