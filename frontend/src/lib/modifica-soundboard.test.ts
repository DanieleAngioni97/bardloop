import { describe, expect, it } from 'vitest'
import { annulla, corrente, inizia, LIMITE_VOCI, puoAnnullare, puoRipetere, ripeti } from './cronologia'
import {
  assegnaTasto,
  duplica,
  elimina,
  nomePulito,
  primoTastoLibero,
  registra,
  riordinaTastiComeGriglia,
  scambia,
  separaFileGiaImportati,
  separaVariantiGiaPresenti,
  sposta,
  suonoVicino,
  tastiAssegnati,
} from './modifica-soundboard'
import { TASTI_RIQUADRI, suoniInOrdine, type Soundboard, type Suono } from './soundboard'

/** Un suono di prova: i campi che non servono ai test hanno valori qualunque. */
const suono = (id: string, gruppo: string, extra: Partial<Suono> = {}): Suono => ({
  id,
  nome: id.toUpperCase(),
  tipo: 'colpo',
  gruppo,
  varianti: [{ file: `${id}.wav`, durata_s: 1 }],
  volume: 0.8,
  dissolvenza_ms: 0,
  ...extra,
})

const tavola = (suoni: Suono[], extra: Partial<Soundboard> = {}): Soundboard => ({
  id: 'sb',
  nome: 'Prova',
  ambientazione: null,
  gruppi: ['Uno', 'Due'],
  suoni,
  scene: [],
  ducking: true,
  ...extra,
})

describe('cronologia della soundboard', () => {
  const base = tavola([suono('a', 'Uno')])

  it('registra una modifica e la annulla e ripristina', () => {
    const dopo = tavola([suono('a', 'Uno'), suono('b', 'Uno')])
    let c = registra(inizia(base), dopo, 'Aggiunto B')
    expect(corrente(c)).toBe(dopo)
    c = annulla(c)
    expect(corrente(c)).toBe(base)
    c = ripeti(c)
    expect(corrente(c)).toBe(dopo)
  })

  it('una modifica nuova dopo un annulla azzera il ripristino', () => {
    let c = registra(inizia(base), tavola([suono('b', 'Uno')]), 'B')
    c = annulla(c)
    expect(puoRipetere(c)).toBe(true)
    c = registra(c, tavola([suono('c', 'Uno')]), 'C')
    expect(puoRipetere(c)).toBe(false)
    expect(c.voci.map((v) => v.etichetta)).toEqual(['Scheda aperta', 'C'])
  })

  it('una soundboard uguale per valore non aggiunge voci', () => {
    const c = inizia(base)
    expect(registra(c, base, 'Niente')).toBe(c)
    expect(registra(c, structuredClone(base), 'Niente')).toBe(c)
    expect(puoAnnullare(registra(c, structuredClone(base), 'Niente'))).toBe(false)
  })

  it('tiene al massimo LIMITE_VOCI stati e butta i più vecchi', () => {
    let c = inizia(tavola([], { nome: '0' }))
    for (let i = 1; i <= LIMITE_VOCI + 5; i++) c = registra(c, tavola([], { nome: String(i) }), `passo ${i}`)
    expect(c.voci).toHaveLength(LIMITE_VOCI)
    expect(corrente(c).nome).toBe(String(LIMITE_VOCI + 5))
    expect(c.voci[0].stato.nome).toBe('6')
  })
})

describe('tasti stabili', () => {
  it('i tasti validi sono 33: lettere e cifre senza S, N, M del lettore', () => {
    expect(TASTI_RIQUADRI).toHaveLength(33)
    for (const t of ['s', 'n', 'm']) expect(TASTI_RIQUADRI).not.toContain(t)
  })

  it('tastiAssegnati elenca solo i suoni con un tasto', () => {
    const t = tavola([suono('a', 'Uno', { tasto: '1' }), suono('b', 'Uno', { tasto: null }), suono('c', 'Due')])
    expect([...tastiAssegnati(t)]).toEqual([['a', '1']])
  })

  describe('primoTastoLibero', () => {
    it('su una soundboard vuota è il primo tasto della tastiera', () => {
      expect(primoTastoLibero(tavola([]))).toBe(TASTI_RIQUADRI[0])
    })

    it('salta i tasti usati, anche quelli lasciati dai buchi', () => {
      const t = tavola([suono('a', 'Uno', { tasto: '1' }), suono('b', 'Uno', { tasto: '3' }), suono('c', 'Uno', { tasto: null })])
      expect(primoTastoLibero(t)).toBe('2')
    })

    it('non dà mai i tasti del lettore e restituisce null quando sono finiti', () => {
      const tutti = TASTI_RIQUADRI.map((k, i) => suono(`s${i}`, 'Uno', { tasto: k }))
      expect(primoTastoLibero(tavola(tutti))).toBeNull()
      const senzaUltimo = tutti.slice(0, -1)
      expect(primoTastoLibero(tavola(senzaUltimo))).toBe(TASTI_RIQUADRI[TASTI_RIQUADRI.length - 1])
    })
  })

  describe('assegnaTasto', () => {
    const t = tavola([suono('a', 'Uno', { tasto: '1' }), suono('b', 'Uno', { tasto: '2' }), suono('c', 'Due')])

    it('assegna un tasto libero e lascia gli altri suoni com\'erano', () => {
      const r = assegnaTasto(t, 'c', 'q')
      expect(r.esito).toBe('assegnato')
      if (r.esito !== 'assegnato') return
      expect(r.tavola.suoni.find((s) => s.id === 'c')?.tasto).toBe('q')
      expect(r.tavola.suoni[0]).toBe(t.suoni[0])
      expect(t.suoni[2].tasto).toBeUndefined()
    })

    it('accetta le maiuscole e le porta in minuscolo', () => {
      const r = assegnaTasto(t, 'c', 'Q')
      expect(r.esito === 'assegnato' && r.tavola.suoni[2].tasto).toBe('q')
    })

    it('un tasto occupato non cambia niente: dice da chi e offre lo scambio', () => {
      const r = assegnaTasto(t, 'a', '2')
      expect(r.esito).toBe('occupato')
      if (r.esito !== 'occupato') return
      expect(r.da.id).toBe('b')
      const tasti = Object.fromEntries(r.scambio.suoni.map((s) => [s.id, s.tasto]))
      expect(tasti).toEqual({ a: '2', b: '1', c: undefined })
    })

    it('lo scambio con un suono che non ha tasto lo lascia senza', () => {
      const r = assegnaTasto(t, 'c', '1')
      expect(r.esito).toBe('occupato')
      if (r.esito !== 'occupato') return
      const tasti = Object.fromEntries(r.scambio.suoni.map((s) => [s.id, s.tasto ?? null]))
      expect(tasti).toEqual({ a: null, b: '2', c: '1' })
    })

    it('lo stesso tasto già suo è un assegnato senza cambiare la soundboard', () => {
      const r = assegnaTasto(t, 'a', '1')
      expect(r).toEqual({ esito: 'assegnato', tavola: t })
      expect(r.esito === 'assegnato' && r.tavola).toBe(t)
    })

    it('null toglie il tasto', () => {
      const r = assegnaTasto(t, 'a', null)
      expect(r.esito === 'assegnato' && r.tavola.suoni[0].tasto).toBeNull()
    })

    it('rifiuta i tasti del lettore, la punteggiatura e più caratteri', () => {
      for (const k of ['s', 'n', 'M', ',', 'ab', '', ' ']) expect(assegnaTasto(t, 'c', k)).toEqual({ esito: 'non-valido' })
    })

    it('un suono che non c\'è', () => {
      expect(assegnaTasto(t, 'zzz', 'q')).toEqual({ esito: 'suono-mancante' })
    })
  })

  describe('riordinaTastiComeGriglia', () => {
    it('dà i tasti nell\'ordine in cui i suoni stanno nella griglia, gruppo dopo gruppo', () => {
      // nell'array «b» è prima di «a», ma la griglia mostra prima il gruppo Uno
      const t = tavola([suono('b', 'Due', { tasto: '1' }), suono('a', 'Uno', { tasto: '9' }), suono('c', 'Uno', { tasto: null })])
      const r = riordinaTastiComeGriglia(t)
      expect(suoniInOrdine(r).map((s) => [s.id, s.tasto])).toEqual([
        ['a', TASTI_RIQUADRI[0]],
        ['c', TASTI_RIQUADRI[1]],
        ['b', TASTI_RIQUADRI[2]],
      ])
    })

    it('oltre il 33° suono il tasto è null, e i tasti restano unici', () => {
      const suoni = Array.from({ length: 40 }, (_, i) => suono(`s${i}`, 'Uno', { tasto: i < 33 ? TASTI_RIQUADRI[32 - i] : null }))
      const r = riordinaTastiComeGriglia(tavola(suoni))
      expect(r.suoni.slice(0, 33).map((s) => s.tasto)).toEqual(TASTI_RIQUADRI)
      expect(r.suoni.slice(33).every((s) => s.tasto === null)).toBe(true)
    })

    it('i suoni di un gruppo che non esiste restano senza tasto, e non ne occupano', () => {
      const t = tavola([suono('x', 'Fantasma', { tasto: '1' }), suono('a', 'Uno')])
      const r = riordinaTastiComeGriglia(t)
      expect(r.suoni.find((s) => s.id === 'x')?.tasto).toBeNull()
      expect(r.suoni.find((s) => s.id === 'a')?.tasto).toBe(TASTI_RIQUADRI[0])
    })

    it('già in ordine: restituisce la stessa soundboard; vuota: idem', () => {
      const t = tavola([suono('a', 'Uno', { tasto: TASTI_RIQUADRI[0] }), suono('b', 'Uno', { tasto: TASTI_RIQUADRI[1] })])
      expect(riordinaTastiComeGriglia(t)).toBe(t)
      const vuota = tavola([])
      expect(riordinaTastiComeGriglia(vuota)).toBe(vuota)
    })
  })
})

/** Gli id di un gruppo come appaiono nella griglia. */
const inGruppo = (t: Soundboard, gruppo: string) => suoniInOrdine(t).filter((s) => s.gruppo === gruppo).map((s) => s.id)

describe('spostare, scambiare, duplicare, eliminare', () => {
  // Uno: a b c · Due: d e · Vuoto: niente; con i tasti 1..5
  const base = () =>
    tavola(
      [
        suono('a', 'Uno', { tasto: '1' }),
        suono('b', 'Uno', { tasto: '2' }),
        suono('c', 'Uno', { tasto: '3' }),
        suono('d', 'Due', { tasto: '4' }),
        suono('e', 'Due', { tasto: '5' }),
      ],
      { gruppi: ['Uno', 'Due', 'Vuoto'] },
    )

  describe('sposta', () => {
    it('dentro il gruppo: l\'indice conta i suoni senza quello spostato', () => {
      const t = base()
      expect(inGruppo(sposta(t, 'c', 'Uno', 0), 'Uno')).toEqual(['c', 'a', 'b'])
      expect(inGruppo(sposta(t, 'a', 'Uno', 1), 'Uno')).toEqual(['b', 'a', 'c'])
      expect(inGruppo(sposta(t, 'a', 'Uno', 2), 'Uno')).toEqual(['b', 'c', 'a'])
    })

    it('in un altro gruppo, alla posizione data, e ne prende il nome', () => {
      const r = sposta(base(), 'a', 'Due', 1)
      expect(inGruppo(r, 'Due')).toEqual(['d', 'a', 'e'])
      expect(inGruppo(r, 'Uno')).toEqual(['b', 'c'])
      expect(r.suoni.find((s) => s.id === 'a')?.gruppo).toBe('Due')
    })

    it('in testa, in coda e in un gruppo vuoto; indici fuori misura si fermano ai bordi', () => {
      const t = base()
      expect(inGruppo(sposta(t, 'a', 'Due', 0), 'Due')).toEqual(['a', 'd', 'e'])
      expect(inGruppo(sposta(t, 'a', 'Due', 2), 'Due')).toEqual(['d', 'e', 'a'])
      expect(inGruppo(sposta(t, 'a', 'Due', 99), 'Due')).toEqual(['d', 'e', 'a'])
      expect(inGruppo(sposta(t, 'a', 'Due', -4), 'Due')).toEqual(['a', 'd', 'e'])
      expect(inGruppo(sposta(t, 'a', 'Vuoto', 0), 'Vuoto')).toEqual(['a'])
      expect(inGruppo(sposta(t, 'a', 'Vuoto', 7), 'Vuoto')).toEqual(['a'])
    })

    it('l\'ultimo suono di un gruppo lo lascia vuoto', () => {
      const t = tavola([suono('x', 'Uno'), suono('y', 'Due')])
      const r = sposta(t, 'x', 'Due', 0)
      expect(inGruppo(r, 'Uno')).toEqual([])
      expect(inGruppo(r, 'Due')).toEqual(['x', 'y'])
    })

    it('il tasto lo segue e gli altri non cambiano', () => {
      const r = sposta(base(), 'a', 'Due', 0)
      expect(Object.fromEntries(tastiAssegnati(r))).toEqual({ a: '1', b: '2', c: '3', d: '4', e: '5' })
    })

    it('stessa posizione, suono o gruppo che non ci sono: restituisce la stessa soundboard', () => {
      const t = base()
      expect(sposta(t, 'a', 'Uno', 0)).toBe(t)
      expect(sposta(t, 'b', 'Uno', 1)).toBe(t)
      expect(sposta(t, 'c', 'Uno', 50)).toBe(t)
      expect(sposta(t, 'zzz', 'Uno', 0)).toBe(t)
      expect(sposta(t, 'a', 'Fantasma', 0)).toBe(t)
    })

    it('non modifica l\'originale e lascia stare i suoni di un gruppo che non esiste', () => {
      const t = tavola([suono('x', 'Fantasma'), suono('a', 'Uno'), suono('b', 'Uno')])
      const copia = structuredClone(t)
      const r = sposta(t, 'b', 'Uno', 0)
      expect(t).toEqual(copia)
      expect(r.suoni.find((s) => s.id === 'x')).toBe(t.suoni[0])
      expect(inGruppo(r, 'Uno')).toEqual(['b', 'a'])
    })

    it('funziona con l\'array in ordine sfalsato rispetto ai gruppi', () => {
      const t = tavola([suono('d', 'Due'), suono('a', 'Uno'), suono('e', 'Due'), suono('b', 'Uno')])
      expect(inGruppo(sposta(t, 'a', 'Due', 1), 'Due')).toEqual(['d', 'a', 'e'])
      expect(inGruppo(sposta(t, 'e', 'Uno', 0), 'Uno')).toEqual(['e', 'a', 'b'])
    })

    it('con più di 33 suoni i tasti restano quelli di ognuno', () => {
      const suoni = Array.from({ length: 40 }, (_, i) => suono(`s${i}`, 'Uno', { tasto: i < 33 ? TASTI_RIQUADRI[i] : null }))
      const t = tavola(suoni)
      const r = sposta(t, 's39', 'Uno', 0)
      expect(r.suoni.map((s) => s.id)).toHaveLength(40)
      expect(suoniInOrdine(r)[0].id).toBe('s39')
      for (const s of t.suoni) expect(r.suoni.find((x) => x.id === s.id)?.tasto).toBe(s.tasto)
    })
  })

  describe('scambia', () => {
    it('tra gruppi diversi ognuno prende il posto dell\'altro, tasti compresi nel suono', () => {
      const r = scambia(base(), 'a', 'd')
      expect(inGruppo(r, 'Uno')).toEqual(['d', 'b', 'c'])
      expect(inGruppo(r, 'Due')).toEqual(['a', 'e'])
      expect(r.suoni.find((s) => s.id === 'a')).toMatchObject({ gruppo: 'Due', tasto: '1' })
      expect(r.suoni.find((s) => s.id === 'd')).toMatchObject({ gruppo: 'Uno', tasto: '4' })
    })

    it('nello stesso gruppo cambia l\'ordine', () => {
      expect(inGruppo(scambia(base(), 'a', 'c'), 'Uno')).toEqual(['c', 'b', 'a'])
    })

    it('è simmetrica', () => {
      const t = base()
      expect(scambia(t, 'b', 'e')).toEqual(scambia(t, 'e', 'b'))
    })

    it('con l\'array sfalsato scambia i posti visibili', () => {
      const t = tavola([suono('d', 'Due'), suono('a', 'Uno'), suono('e', 'Due'), suono('b', 'Uno')])
      const r = scambia(t, 'a', 'e')
      expect(inGruppo(r, 'Uno')).toEqual(['e', 'b'])
      expect(inGruppo(r, 'Due')).toEqual(['d', 'a'])
    })

    it('stesso suono o suoni che non ci sono: la stessa soundboard', () => {
      const t = base()
      expect(scambia(t, 'a', 'a')).toBe(t)
      expect(scambia(t, 'a', 'zzz')).toBe(t)
      expect(scambia(t, 'zzz', 'a')).toBe(t)
    })

    it('non modifica l\'originale', () => {
      const t = base()
      const copia = structuredClone(t)
      scambia(t, 'a', 'e')
      expect(t).toEqual(copia)
    })
  })

  describe('duplica', () => {
    it('mette la copia subito dopo l\'originale, con le stesse varianti e un id nuovo', () => {
      const t = base()
      const { tavola: r, id } = duplica(t, 'b', 'nuovo')
      expect(id).toBe('nuovo')
      expect(inGruppo(r, 'Uno')).toEqual(['a', 'b', 'nuovo', 'c'])
      const copia = r.suoni.find((s) => s.id === 'nuovo')!
      const originale = t.suoni[1]
      expect(copia.varianti).toEqual(originale.varianti)
      expect(copia.varianti).not.toBe(originale.varianti)
      expect(copia).toMatchObject({ gruppo: 'Uno', tipo: 'colpo', volume: 0.8 })
      expect(r.suoni.find((s) => s.id === 'b')).toBe(originale)
    })

    it('il tasto della copia è il primo libero, non quello dell\'originale', () => {
      const { tavola: r } = duplica(base(), 'b', 'nuovo')
      expect(r.suoni.find((s) => s.id === 'nuovo')?.tasto).toBe('6')
      expect(new Set(tastiAssegnati(r).values()).size).toBe(6)
    })

    it('senza tasti liberi la copia non ne ha', () => {
      const suoni = TASTI_RIQUADRI.map((k, i) => suono(`s${i}`, 'Uno', { tasto: k }))
      const { tavola: r, id } = duplica(tavola(suoni), 's3', 'nuovo')
      expect(r.suoni).toHaveLength(34)
      expect(r.suoni.find((s) => s.id === id)?.tasto).toBeNull()
    })

    it('copia anche l\'intervallo dei suoni sparsi senza condividerlo', () => {
      const t = tavola([suono('a', 'Uno', { tipo: 'sparso', intervallo_s: [10, 30] })])
      const { tavola: r } = duplica(t, 'a', 'nuovo')
      const copia = r.suoni[1]
      expect(copia.intervallo_s).toEqual([10, 30])
      expect(copia.intervallo_s).not.toBe(t.suoni[0].intervallo_s)
    })

    it('il nome diventa «… copia», poi «… copia 2», senza accumulare «copia copia»', () => {
      let t = base()
      t = duplica(t, 'b', 'b1').tavola
      t = duplica(t, 'b', 'b2').tavola
      t = duplica(t, 'b1', 'b3').tavola
      const nome = (id: string) => t.suoni.find((s) => s.id === id)?.nome
      expect([nome('b1'), nome('b2'), nome('b3')]).toEqual(['B copia', 'B copia 2', 'B copia 3'])
    })

    it('le scene non cambiano', () => {
      const t = { ...base(), scene: [{ id: 'sc', nome: 'Scena', suoni: { b: 0.5 } }] }
      expect(duplica(t, 'b', 'nuovo').tavola.scene).toBe(t.scene)
    })

    it('senza id dato ne crea uno nuovo e diverso da quelli che ci sono', () => {
      const { id } = duplica(base(), 'a')
      expect(id).toMatch(/^suono-/)
    })

    it('un suono che non c\'è: niente cambia e l\'id è null', () => {
      const t = base()
      expect(duplica(t, 'zzz', 'nuovo')).toEqual({ tavola: t, id: null })
      expect(duplica(t, 'zzz', 'nuovo').tavola).toBe(t)
    })
  })

  describe('elimina', () => {
    it('toglie il suono e il suo id da tutte le scene', () => {
      const t: Soundboard = {
        ...base(),
        scene: [
          { id: 's1', nome: 'Uno', suoni: { a: 1, b: 0.5 } },
          { id: 's2', nome: 'Due', suoni: { c: 0.3 } },
          { id: 's3', nome: 'Tre', suoni: { b: 0.9 } },
        ],
      }
      const r = elimina(t, 'b')
      expect(r.suoni.map((s) => s.id)).toEqual(['a', 'c', 'd', 'e'])
      expect(r.scene.map((s) => s.suoni)).toEqual([{ a: 1 }, { c: 0.3 }, {}])
      // le scene che non lo avevano restano gli stessi oggetti; quelle svuotate restano, vuote
      expect(r.scene[1]).toBe(t.scene[1])
      expect(r.scene).toHaveLength(3)
    })

    it('i tasti degli altri suoni non scorrono', () => {
      const r = elimina(base(), 'a')
      expect(Object.fromEntries(tastiAssegnati(r))).toEqual({ b: '2', c: '3', d: '4', e: '5' })
    })

    it('le scene con id orfani già prima non vanno in crash e non si toccano oltre il suono tolto', () => {
      const t = { ...base(), scene: [{ id: 's1', nome: 'Vecchia', suoni: { fantasma: 1, a: 0.5 } }] }
      expect(elimina(t, 'a').scene[0].suoni).toEqual({ fantasma: 1 })
    })

    it('l\'ultimo suono lascia la soundboard vuota; senza suoni e senza scene funziona', () => {
      const r = elimina(tavola([suono('a', 'Uno')]), 'a')
      expect(r.suoni).toEqual([])
      expect(suoniInOrdine(r)).toEqual([])
    })

    it('un suono che non c\'è: la stessa soundboard; l\'originale non cambia', () => {
      const t = { ...base(), scene: [{ id: 's1', nome: 'S', suoni: { a: 1 } }] }
      const copia = structuredClone(t)
      expect(elimina(t, 'zzz')).toBe(t)
      elimina(t, 'a')
      expect(t).toEqual(copia)
    })
  })
})

describe('nome pulito dall\'importazione', () => {
  it('toglie estensione, trattini e underscore, e mette la maiuscola', () => {
    expect(nomePulito('corvi_nero-01.wav')).toBe('Corvi nero 01')
    expect(nomePulito('porta.MP3')).toBe('Porta')
    expect(nomePulito('già pronto.flac')).toBe('Già pronto')
  })

  it('toglie le cartelle, di tutti e due i sistemi', () => {
    expect(nomePulito('suoni/animali/corvi.wav')).toBe('Corvi')
    expect(nomePulito('C:\\suoni\\porta_grande.wav')).toBe('Porta grande')
  })

  it('riduce gli spazi doppi e lascia il resto com\'è, punti interni compresi', () => {
    expect(nomePulito('a - b  c.ogg')).toBe('A b c')
    expect(nomePulito('Dr. Who.ogg')).toBe('Dr. Who')
    expect(nomePulito('Corvi 2.wav')).toBe('Corvi 2')
    expect(nomePulito('senza estensione')).toBe('Senza estensione')
  })

  it('un nome che resta vuoto diventa «Suono»', () => {
    expect(nomePulito('.wav')).toBe('Suono')
    expect(nomePulito('___.wav')).toBe('Suono')
    expect(nomePulito('')).toBe('Suono')
  })
})

describe('doppioni dall\'importazione', () => {
  const t = tavola([suono('a', 'Uno', { varianti: [{ file: 'Corvi.wav', durata_s: 2 }, { file: 'Corvi 2.wav', durata_s: 2 }] }), suono('b', 'Uno')])
  const registro = [
    { nome: 'Corvi.wav', peso: 1000, file: 'Corvi.wav' },
    { nome: 'vecchio.wav', peso: 5, file: 'vecchio.wav' }, // il suono che lo usava è stato eliminato
  ]
  const f = (name: string, size: number) => ({ name, size })

  it('lo stesso file (nome e peso) già importato e ancora in uso non si reimporta', () => {
    const r = separaFileGiaImportati([f('Corvi.wav', 1000)], registro, t)
    expect(r.nuovi).toEqual([])
    expect(r.gia).toEqual([{ file: f('Corvi.wav', 1000), suono: t.suoni[0] }])
  })

  it('stesso nome ma peso diverso è un altro file; stesso peso ma nome diverso pure', () => {
    const files = [f('Corvi.wav', 1001), f('Gufi.wav', 1000)]
    const r = separaFileGiaImportati(files, registro, t)
    expect(r.nuovi).toEqual(files)
    expect(r.gia).toEqual([])
  })

  it('se il suono che lo usava non c\'è più, il file si può importare di nuovo', () => {
    const r = separaFileGiaImportati([f('vecchio.wav', 5)], registro, t)
    expect(r.nuovi).toHaveLength(1)
  })

  it('lo stesso file due volte nella stessa scelta entra una volta sola', () => {
    const r = separaFileGiaImportati([f('Nuovo.wav', 9), f('Nuovo.wav', 9), f('Altro.wav', 9)], registro, t)
    expect(r.nuovi.map((x) => x.name)).toEqual(['Nuovo.wav', 'Altro.wav'])
    expect(r.gia).toEqual([{ file: f('Nuovo.wav', 9), suono: null }])
  })

  it('mantiene l\'ordine dei nuovi e funziona con registro e scelta vuoti', () => {
    expect(separaFileGiaImportati([], registro, t)).toEqual({ nuovi: [], gia: [] })
    const files = [f('x.wav', 1), f('y.wav', 2)]
    expect(separaFileGiaImportati(files, [], tavola([])).nuovi).toEqual(files)
  })

  it('una variante con lo stesso id di file di una già nella soundboard è un doppione', () => {
    const nuova = { file: 'Corvi 2.wav', durata_s: 2 }
    const altra = { file: 'Gufi.wav', durata_s: 1 }
    const r = separaVariantiGiaPresenti(t, [nuova, altra])
    expect(r.nuove).toEqual([altra])
    expect(r.presenti).toEqual([{ variante: nuova, suono: t.suoni[0] }])
  })

  it('lo stesso id due volte nella stessa scelta vale una volta', () => {
    const v = { file: 'Nuovo.wav', durata_s: 1 }
    const r = separaVariantiGiaPresenti(t, [v, { ...v }])
    expect(r.nuove).toEqual([v])
    expect(r.presenti).toEqual([{ variante: v, suono: null }])
  })

  it('niente varianti o soundboard vuota', () => {
    expect(separaVariantiGiaPresenti(t, [])).toEqual({ nuove: [], presenti: [] })
    const v = { file: 'a.wav', durata_s: 1 }
    expect(separaVariantiGiaPresenti(tavola([]), [v]).nuove).toEqual([v])
  })
})

describe('navigazione con le frecce', () => {
  // con 3 colonne: Uno = [a b c / d e] · Due = [f g] · Vuoto · Tre = [h]
  const t = tavola(
    [
      ...['a', 'b', 'c', 'd', 'e'].map((id) => suono(id, 'Uno')),
      ...['f', 'g'].map((id) => suono(id, 'Due')),
      suono('h', 'Tre'),
    ],
    { gruppi: ['Uno', 'Due', 'Vuoto', 'Tre'] },
  )
  const va = (da: string | null, d: 'su' | 'giu' | 'sinistra' | 'destra', colonne = 3) => suonoVicino(t, da, d, colonne)

  it('destra e sinistra seguono l\'ordine di lettura, a capo e tra gruppi, saltando i gruppi vuoti', () => {
    expect(va('a', 'destra')).toBe('b')
    expect(va('c', 'destra')).toBe('d')
    expect(va('e', 'destra')).toBe('f')
    expect(va('g', 'destra')).toBe('h')
    expect(va('d', 'sinistra')).toBe('c')
    expect(va('f', 'sinistra')).toBe('e')
    expect(va('h', 'sinistra')).toBe('g')
  })

  it('giù tiene la colonna; su una riga più corta va all\'ultimo riquadro', () => {
    expect(va('a', 'giu')).toBe('d')
    expect(va('b', 'giu')).toBe('e')
    expect(va('c', 'giu')).toBe('e')
  })

  it('giù dall\'ultima riga passa al gruppo dopo, in prima riga, senza uscire dalla riga', () => {
    expect(va('d', 'giu')).toBe('f')
    expect(va('e', 'giu')).toBe('g')
    expect(va('c', 'giu')).toBe('e')
    expect(va('g', 'giu')).toBe('h')
  })

  it('su è il contrario, e dal primo riquadro di un gruppo va all\'ultima riga di quello prima', () => {
    expect(va('d', 'su')).toBe('a')
    expect(va('e', 'su')).toBe('b')
    expect(va('f', 'su')).toBe('d')
    expect(va('g', 'su')).toBe('e')
    expect(va('h', 'su')).toBe('f')
  })

  it('ai bordi resta dov\'è', () => {
    expect(va('a', 'sinistra')).toBe('a')
    expect(va('a', 'su')).toBe('a')
    expect(va('b', 'su')).toBe('b')
    expect(va('h', 'destra')).toBe('h')
    expect(va('h', 'giu')).toBe('h')
  })

  it('senza partenza valida va al primo; senza suoni, null', () => {
    for (const d of ['su', 'giu', 'sinistra', 'destra'] as const) {
      expect(va(null, d)).toBe('a')
      expect(va('zzz', d)).toBe('a')
    }
    expect(suonoVicino(tavola([]), null, 'destra', 3)).toBeNull()
    expect(suonoVicino(tavola([]), 'a', 'giu', 3)).toBeNull()
  })

  it('un suono di un gruppo che non esiste non è nella griglia', () => {
    const conFantasma = tavola([suono('x', 'Fantasma'), suono('a', 'Uno')])
    expect(suonoVicino(conFantasma, 'x', 'destra', 3)).toBe('a')
    expect(suonoVicino(conFantasma, 'a', 'sinistra', 3)).toBe('a')
  })

  it('con una colonna sola su e giù sono sinistra e destra', () => {
    expect(va('a', 'giu', 1)).toBe('b')
    expect(va('b', 'su', 1)).toBe('a')
    expect(va('e', 'giu', 1)).toBe('f')
  })

  it('colonne zero, negative o non intere valgono almeno una', () => {
    expect(va('a', 'giu', 0)).toBe('b')
    expect(va('a', 'giu', -2)).toBe('b')
    expect(va('a', 'giu', Number.NaN)).toBe('b')
    expect(va('a', 'giu', 3.9)).toBe('d')
  })

  it('con più di 33 suoni percorre tutta la griglia', () => {
    const molti = tavola(Array.from({ length: 40 }, (_, i) => suono(`s${i}`, 'Uno')))
    expect(suonoVicino(molti, 's30', 'giu', 8)).toBe('s38')
    expect(suonoVicino(molti, 's35', 'giu', 8)).toBe('s35')
    expect(suonoVicino(molti, 's39', 'destra', 8)).toBe('s39')
    expect(suonoVicino(molti, 's32', 'sinistra', 8)).toBe('s31')
    expect(suonoVicino(molti, 's39', 'su', 8)).toBe('s31')
  })
})
