import { describe, expect, it } from 'vitest'
import { fai, inizia, annulla, corrente } from './cronologia'
import { TASTI_RIQUADRI, type Scena, type Soundboard, type Suono } from './soundboard'
import {
  aggiungiGruppo,
  aggiungiAScena,
  aggiungiConTasti,
  conTipo,
  azioneDellaPagina,
  eliminaGruppo,
  eliminaScena,
  rinominaGruppo,
  rinominaScena,
  sostituisciCorrente,
  scenaDaAccesi,
  suonoDelTasto,
  tastoConMod,
  type ContestoPagina,
  type TastoPagina,
} from './pagina-soundboard'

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

const scena = (id: string, suoni: Record<string, number>): Scena => ({ id, nome: `Scena ${id}`, suoni })

const tavola = (suoni: Suono[], gruppi = ['Ambiente', 'Colpi'], scene: Scena[] = []): Soundboard => ({
  id: 't',
  nome: 'Taverna',
  ambientazione: null,
  gruppi,
  suoni,
  scene,
  ducking: true,
})

describe('gruppi', () => {
  const t = tavola([suono('a', 'Ambiente'), suono('b', 'Colpi'), suono('c', 'Colpi')])

  it('un gruppo nuovo prende un nome che non c’è già', () => {
    const uno = aggiungiGruppo(t)
    expect(uno.nome).toBe('Nuovo gruppo')
    expect(uno.tavola.gruppi).toEqual(['Ambiente', 'Colpi', 'Nuovo gruppo'])
    expect(aggiungiGruppo(uno.tavola).nome).toBe('Nuovo gruppo 2')
  })

  it('rinominare un gruppo porta con sé i suoni', () => {
    const r = rinominaGruppo(t, 'Colpi', ' Combattimento ')
    expect(r.esito).toBe('ok')
    if (r.esito !== 'ok') return
    expect(r.tavola.gruppi).toEqual(['Ambiente', 'Combattimento'])
    expect(r.tavola.suoni.map((s) => s.gruppo)).toEqual(['Ambiente', 'Combattimento', 'Combattimento'])
  })

  it('rinominare con lo stesso nome, vuoto o di un altro gruppo non cambia niente', () => {
    expect(rinominaGruppo(t, 'Colpi', 'Colpi').esito).toBe('uguale')
    expect(rinominaGruppo(t, 'Colpi', '   ').esito).toBe('vuoto')
    expect(rinominaGruppo(t, 'Colpi', 'ambiente').esito).toBe('esiste')
  })

  it('eliminare un gruppo manda i suoni in quello vicino, in coda', () => {
    const e = eliminaGruppo(t, 'Colpi')
    expect(e).not.toBeNull()
    expect(e!.verso).toBe('Ambiente')
    expect(e!.spostati).toBe(2)
    expect(e!.tavola.gruppi).toEqual(['Ambiente'])
    expect(e!.tavola.suoni.map((s) => [s.id, s.gruppo])).toEqual([
      ['a', 'Ambiente'],
      ['b', 'Ambiente'],
      ['c', 'Ambiente'],
    ])
  })

  it('il primo gruppo manda i suoni nel successivo; l’ultimo gruppo rimasto non si elimina', () => {
    expect(eliminaGruppo(t, 'Ambiente')!.verso).toBe('Colpi')
    expect(eliminaGruppo(tavola([], ['Solo']), 'Solo')).toBeNull()
    expect(eliminaGruppo(t, 'Non c’è')).toBeNull()
  })
})

describe('scene', () => {
  const t = tavola([suono('a', 'Ambiente'), suono('b', 'Colpi', { volume: 0.5 })], ['Ambiente', 'Colpi'], [scena('1', { a: 0.8 })])

  it('salvare i suoni accesi crea una scena col volume di ora, o quello del suono', () => {
    const r = scenaDaAccesi(t, ['a', 'b'], { a: 0.3 }, 'nuova')
    expect(r.id).toBe('nuova')
    expect(r.tavola.scene.at(-1)).toEqual({ id: 'nuova', nome: 'Scena 2', suoni: { a: 0.3, b: 0.5 } })
  })

  it('rinominare e togliere una scena', () => {
    expect(rinominaScena(t, '1', ' Sera ').scene[0].nome).toBe('Sera')
    expect(rinominaScena(t, '1', '  ')).toBe(t)
    expect(rinominaScena(t, 'x', 'Sera')).toBe(t)
    expect(eliminaScena(t, '1').scene).toEqual([])
    expect(eliminaScena(t, 'x')).toBe(t)
  })
})

const ev = (key: string, extra: Partial<TastoPagina> = {}): TastoPagina => ({
  key,
  ctrlKey: false,
  metaKey: false,
  altKey: false,
  shiftKey: false,
  inCampo: false,
  inInput: false,
  suAltroPulsante: false,
  ...extra,
})
const mod = { metaKey: true }
const ctx = (extra: Partial<ContestoPagina> = {}): ContestoPagina => ({
  modifica: true,
  ascolto: false,
  scelto: 's1',
  ritocco: false,
  stratoAperto: false,
  ...extra,
})
const sb = (azione: string, extra: object = {}) => ({ tipo: 'soundboard', azione, ...extra })

describe('azioneDellaPagina', () => {
  it('Mod+E cambia momento, anche scrivendo in un campo', () => {
    expect(azioneDellaPagina(ev('e', mod), ctx())).toEqual(sb('passa-momento'))
    expect(azioneDellaPagina(ev('E', { ...mod, inCampo: true, inInput: true }), ctx())).toEqual(sb('passa-momento'))
    expect(azioneDellaPagina(ev('e', { ...mod, shiftKey: true }), ctx())).toBeNull()
  })

  it('Mod+Z annulla, Mod+Maiusc+Z e Ctrl+Y ripristinano, in tutti e due i momenti', () => {
    expect(azioneDellaPagina(ev('z', mod), ctx())).toEqual(sb('annulla-modifica'))
    expect(azioneDellaPagina(ev('Z', { ...mod, shiftKey: true }), ctx())).toEqual(sb('ripristina-modifica'))
    expect(azioneDellaPagina(ev('y', { ctrlKey: true }), ctx())).toEqual(sb('ripristina-modifica'))
    expect(azioneDellaPagina(ev('z', mod), ctx({ modifica: false }))).toEqual(sb('annulla-modifica'))
  })

  it('in un campo di testo Mod+Z resta del campo', () => {
    expect(azioneDellaPagina(ev('z', { ...mod, inCampo: true, inInput: true }), ctx())).toBeNull()
  })

  it('Mod+D duplica e Canc o Backspace eliminano, solo in Modifica e con un suono scelto', () => {
    expect(azioneDellaPagina(ev('d', mod), ctx())).toEqual(sb('duplica-suono', { suono: 's1' }))
    expect(azioneDellaPagina(ev('Delete'), ctx())).toEqual(sb('elimina-suono', { suono: 's1' }))
    expect(azioneDellaPagina(ev('Backspace'), ctx())).toEqual(sb('elimina-suono', { suono: 's1' }))
    expect(azioneDellaPagina(ev('Delete'), ctx({ scelto: null }))).toBeNull()
    expect(azioneDellaPagina(ev('Delete'), ctx({ modifica: false }))).toBeNull()
    expect(azioneDellaPagina(ev('d', mod), ctx({ modifica: false }))).toBeNull()
  })

  it('Canc non elimina il suono se il fuoco è su un campo, anche un cursore di volume', () => {
    expect(azioneDellaPagina(ev('Backspace', { inCampo: true, inInput: true }), ctx())).toBeNull()
    expect(azioneDellaPagina(ev('Delete', { inInput: true }), ctx())).toBeNull()
  })

  it('con un pannello o un dialogo aperto i tasti della griglia non valgono, ma «?» e Mod+E sì', () => {
    const c = ctx({ stratoAperto: true })
    expect(azioneDellaPagina(ev('Delete'), c)).toBeNull()
    expect(azioneDellaPagina(ev('d', mod), c)).toBeNull()
    expect(azioneDellaPagina(ev('e', mod), c)).toEqual(sb('passa-momento'))
    expect(azioneDellaPagina(ev('?'), c)).toEqual(sb('apri-tasti'))
  })

  it('Esc chiude il ritocco veloce di Suona, e basta', () => {
    expect(azioneDellaPagina(ev('Escape'), ctx({ modifica: false, ritocco: true }))).toEqual({ tipo: 'chiudi-ritocco' })
    expect(azioneDellaPagina(ev('Escape'), ctx({ modifica: false }))).toBeNull()
    expect(azioneDellaPagina(ev('Escape'), ctx({ modifica: true }))).toBeNull()
    expect(azioneDellaPagina(ev('Escape', { inCampo: true, inInput: true }), ctx({ modifica: false, ritocco: true }))).toBeNull()
  })

  it('mentre ascolta il tasto nuovo prende lettere e cifre, Esc annulla, il resto lo ignora', () => {
    const c = ctx({ ascolto: true })
    expect(azioneDellaPagina(ev('k'), c)).toEqual({ tipo: 'tasto', tasto: 'k' })
    expect(azioneDellaPagina(ev('K', { shiftKey: true }), c)).toEqual({ tipo: 'tasto', tasto: 'k' })
    expect(azioneDellaPagina(ev('Escape'), c)).toEqual({ tipo: 'tasto-esci' })
    expect(azioneDellaPagina(ev('ArrowUp'), c)).toEqual({ tipo: 'ignora' })
    expect(azioneDellaPagina(ev('Delete'), c)).toEqual({ tipo: 'ignora' })
    expect(azioneDellaPagina(ev('Tab'), c)).toBeNull()
    // con il modificatore resta il gestore dei tasti: Mod+E cambia momento anche in ascolto
    expect(azioneDellaPagina(ev('e', mod), c)).toEqual(sb('passa-momento'))
  })

  it('Invio sul suono scelto lo rinomina sul posto, ma non ruba l’Invio degli altri pulsanti', () => {
    expect(azioneDellaPagina(ev('Enter'), ctx())).toEqual(sb('rinomina-suono', { suono: 's1' }))
    expect(azioneDellaPagina(ev('Enter', { suAltroPulsante: true }), ctx())).toBeNull()
    expect(azioneDellaPagina(ev('Enter', { inCampo: true, inInput: true }), ctx())).toBeNull()
    expect(azioneDellaPagina(ev('Enter', { inInput: true }), ctx())).toBeNull()
    expect(azioneDellaPagina(ev('Enter'), ctx({ modifica: false }))).toBeNull()
    expect(azioneDellaPagina(ev('Enter'), ctx({ scelto: null }))).toBeNull()
  })

  it('i tasti normali non sono affari della pagina', () => {
    expect(azioneDellaPagina(ev('q'), ctx())).toBeNull()
    expect(azioneDellaPagina(ev(' '), ctx())).toBeNull()
    expect(azioneDellaPagina(ev('c', mod), ctx())).toBeNull()
  })
})

describe('tastoConMod', () => {
  it('scrive il modificatore come lo legge chi usa il sistema', () => {
    expect(tastoConMod('Z', 'mac')).toBe('Cmd+Z')
    expect(tastoConMod('Z', 'altro')).toBe('Ctrl+Z')
  })
})

describe('suonoDelTasto', () => {
  const t = tavola([suono('a', 'Ambiente', { tasto: 'q' }), suono('b', 'Colpi', { tasto: '7' })])

  it('un tasto del riquadro suona quel suono, maiuscolo o no', () => {
    expect(suonoDelTasto(t, 'q', false)).toBe('a')
    expect(suonoDelTasto(t, 'Q', false)).toBe('a')
    expect(suonoDelTasto(t, '7', false)).toBe('b')
    expect(suonoDelTasto(t, 'w', false)).toBeNull()
  })

  it('in Modifica niente suona', () => {
    expect(suonoDelTasto(t, 'q', true)).toBeNull()
  })

  it('un suono senza tasto non risponde a nessun tasto: la posizione non conta più', () => {
    const senza = tavola([suono('a', 'Ambiente', { tasto: null }), suono('b', 'Colpi', { tasto: null })])
    expect(suonoDelTasto(senza, '1', false)).toBeNull()
    expect(suonoDelTasto(tavola([suono('a', 'Ambiente'), suono('b', 'Colpi')]), '1', false)).toBeNull()
  })
})

describe('aggiungiConTasti', () => {
  it('i suoni nuovi prendono il primo tasto libero, uno dopo l’altro', () => {
    const t = tavola([suono('a', 'Ambiente', { tasto: '1' }), suono('b', 'Colpi', { tasto: '3' })])
    const r = aggiungiConTasti(t, [suono('c', 'Colpi'), suono('d', 'Colpi')])
    expect(r.suoni.map((s) => [s.id, s.tasto])).toEqual([
      ['a', '1'],
      ['b', '3'],
      ['c', '2'],
      ['d', '4'],
    ])
  })

  it('un gruppo che non c’è si aggiunge, e senza tasti liberi il suono resta senza', () => {
    const t = tavola([suono('a', 'Ambiente', { tasto: '1' })])
    const r = aggiungiConTasti(t, [suono('c', 'Altro')])
    expect(r.gruppi).toEqual(['Ambiente', 'Colpi', 'Altro'])
    const piena = tavola(Array.from({ length: 40 }, (_, i) => suono(`s${i}`, 'Ambiente', { tasto: TASTI_RIQUADRI[i] })))
    expect(aggiungiConTasti(piena, [suono('x', 'Ambiente')]).suoni.at(-1)!.tasto).toBeNull()
  })
})

describe('aggiungiConTasti in una posizione', () => {
  const t = tavola([suono('a', 'Colpi', { tasto: '1' }), suono('b', 'Colpi', { tasto: '2' }), suono('z', 'Ambiente', { tasto: '3' })])

  it('i suoni portati tra due riquadri prendono quel posto, nell’ordine in cui arrivano', () => {
    const r = aggiungiConTasti(t, [suono('x', 'Colpi'), suono('y', 'Colpi')], 1)
    expect(r.suoni.filter((s) => s.gruppo === 'Colpi').map((s) => s.id)).toEqual(['a', 'x', 'y', 'b'])
    expect(r.suoni.find((s) => s.id === 'x')!.tasto).toBe('4')
    expect(r.suoni.find((s) => s.id === 'y')!.tasto).toBe('5')
  })

  it('oltre la fine, o senza posizione, vanno in coda', () => {
    expect(aggiungiConTasti(t, [suono('x', 'Colpi')], 9).suoni.map((s) => s.id)).toEqual(['a', 'b', 'x', 'z'])
    expect(aggiungiConTasti(t, [suono('x', 'Colpi')]).suoni.map((s) => s.id)).toEqual(['a', 'b', 'z', 'x'])
  })
})

describe('aggiungiAScena', () => {
  const t = tavola([suono('a', 'Colpi', { volume: 0.6 }), suono('b', 'Colpi')], ['Colpi'], [scena('1', { b: 0.5 })])

  it('il suono entra nella scena col suo volume', () => {
    const r = aggiungiAScena(t, 'a', '1')
    expect(r.scene[0].suoni).toEqual({ b: 0.5, a: 0.6 })
  })

  it('un suono già nella scena, o una scena o un suono che non ci sono: non cambia niente', () => {
    expect(aggiungiAScena(t, 'b', '1')).toBe(t)
    expect(aggiungiAScena(t, 'a', 'x')).toBe(t)
    expect(aggiungiAScena(t, 'x', '1')).toBe(t)
  })
})

describe('conTipo', () => {
  const t = tavola([suono('a', 'Colpi', { tipo: 'colpo' }), suono('b', 'Colpi', { tipo: 'sparso', intervallo_s: [5, 8] })])

  it('cambia il tipo; uno sparso nuovo prende l’intervallo di partenza, uno che ce l’ha lo tiene', () => {
    expect(conTipo(t, 'a', 'loop').suoni[0].tipo).toBe('loop')
    expect(conTipo(t, 'a', 'sparso').suoni[0].intervallo_s).toEqual([10, 30])
    expect(conTipo(t, 'b', 'colpo').suoni[1].intervallo_s).toEqual([5, 8])
    expect(conTipo(conTipo(t, 'b', 'colpo'), 'b', 'sparso').suoni[1].intervallo_s).toEqual([5, 8])
  })

  it('stesso tipo o suono che non c’è: la stessa soundboard', () => {
    expect(conTipo(t, 'a', 'colpo')).toBe(t)
    expect(conTipo(t, 'x', 'loop')).toBe(t)
  })
})

describe('sostituisciCorrente', () => {
  const a = tavola([suono('a', 'Ambiente')])
  const b = { ...a, nome: 'Modificata' }
  const rimessa = { ...b, scene: [] }

  it('il server rimette in ordine la soundboard: vale la sua, nello stesso passo', () => {
    const c = fai(inizia(a), b, 'Cambio')
    const dopo = sostituisciCorrente(c, rimessa)
    expect(dopo.voci).toHaveLength(2)
    expect(corrente(dopo)).toBe(rimessa)
    expect(dopo.voci[1].etichetta).toBe('Cambio')
    // annullare torna al passo di prima, non a una copia
    expect(corrente(annulla(dopo))).toBe(a)
  })

  it('se è la stessa non cambia niente', () => {
    const c = fai(inizia(a), b, 'Cambio')
    expect(sostituisciCorrente(c, b)).toBe(c)
  })
})
