import { describe, expect, it } from 'vitest'
import { fissa } from './tempo'
import { annulla, corrente, fai, inizia, ripeti } from './cronologia'
import type { Sospetto } from '../api'
import {
  aggancia,
  battuteNelTratto,
  conSospettiDelTratto,
  sospettoVicino,
  aggiungiSezione,
  conGrigliaProposta,
  derivaSezioni,
  eliminaSezione,
  errori,
  grigliaPerIlClic,
  conSalto,
  dissolvenzaDiPartenza,
  impostaDissolvenzaSezione,
  impostaGiroBrano,
  impostaGiroSezione,
  leggiIntero,
  transizioneSezione,
  SALTO_NETTO_MS,
  saltoNetto,
  impostaPre,
  rinomina,
  passoCursore,
  saltaAlDoppioClic,
  selezioneVicina,
  sezioneCheSuona,
  spostaSegnaposto,
  type Scheda,
} from './editor'

const scheda = (): Scheda => ({
  versione_formato: 1,
  file: 'a.mp3',
  titolo: 'A',
  durata_s: 100,
  fine_s: 100,
  griglia: fissa(120, 0.5, 4),
  dissolvenze_ms: { salto: 1000, loop: 30 },
  sezioni: [
    { nome: 'INTRO', inizio_s: 0, pre_s: null, a_fine: 'prosegui' },
    { nome: 'A', inizio_s: 10.5, pre_s: null, a_fine: 'loop' },
    { nome: 'B', inizio_s: 20.5, pre_s: 18.5, a_fine: 'loop' },
  ],
})

describe('aggancia', () => {
  it('porta un istante alla battuta più vicina, se l\'aggancio è attivo', () => {
    const g = scheda().griglia
    expect(aggancia(11.4, g, true)).toBeCloseTo(10.5)
    expect(aggancia(11.6, g, true)).toBeCloseTo(12.5)
    expect(aggancia(11.4, g, false)).toBeCloseTo(11.4)
    expect(aggancia(11.4, null, true)).toBeCloseTo(11.4)
  })

  it('non va prima dell\'inizio del brano', () => {
    // battute a -0,1 s e a 1,9 s: la più vicina a 0,1 s è prima dell'inizio
    const g = fissa(120, 1.9, 4)
    expect(aggancia(0.1, g, true)).toBe(0)
  })
})

describe('aggiungiSezione', () => {
  it('inserisce al posto giusto, in loop, con un nome nuovo', () => {
    const s = aggiungiSezione(scheda(), 15)
    expect(s.sezioni.map((x) => [x.nome, x.inizio_s])).toEqual([
      ['INTRO', 0],
      ['A', 10.5],
      ['NUOVA', 15],
      ['B', 20.5],
    ])
    expect(aggiungiSezione(s, 30).sezioni[4].nome).toBe('NUOVA 2')
  })

  it('non inserisce sopra un segnaposto esistente né oltre la fine', () => {
    expect(aggiungiSezione(scheda(), 10.5).sezioni).toHaveLength(3)
    expect(aggiungiSezione(scheda(), 100).sezioni).toHaveLength(3)
  })
})

describe('spostaSegnaposto', () => {
  it('sposta restando tra le sezioni vicine', () => {
    expect(spostaSegnaposto(scheda(), 1, 12).sezioni[1].inizio_s).toBe(12)
    expect(spostaSegnaposto(scheda(), 1, 25).sezioni[1].inizio_s).toBeLessThan(18.5)
    expect(spostaSegnaposto(scheda(), 1, -3).sezioni[1].inizio_s).toBeGreaterThan(0)
  })

  it('porta con sé la pre-sezione', () => {
    const s = spostaSegnaposto(scheda(), 2, 22.5)
    expect([s.sezioni[2].pre_s, s.sezioni[2].inizio_s]).toEqual([20.5, 22.5])
  })

  it('sposta END tra l\'ultima sezione e la durata', () => {
    expect(spostaSegnaposto(scheda(), 'fine', 90).fine_s).toBe(90)
    expect(spostaSegnaposto(scheda(), 'fine', 120).fine_s).toBe(100)
  })
})

describe('impostaPre', () => {
  it('mette o toglie la pre-sezione, mai prima della sezione precedente', () => {
    expect(impostaPre(scheda(), 1, 8).sezioni[1].pre_s).toBe(8)
    expect(impostaPre(scheda(), 1, null).sezioni[1].pre_s).toBeNull()
    expect(impostaPre(scheda(), 2, 5).sezioni[2].pre_s).toBe(10.5)
    expect(impostaPre(scheda(), 2, 30).sezioni[2].pre_s).toBeLessThan(20.5)
  })
})

describe('rinomina ed elimina', () => {
  it('rinomina una sezione', () => {
    expect(rinomina(scheda(), 1, 'STEALTH').sezioni[1].nome).toBe('STEALTH')
  })

  it('elimina, ma lascia sempre almeno una sezione', () => {
    expect(eliminaSezione(scheda(), 1).sezioni.map((x) => x.nome)).toEqual(['INTRO', 'B'])
    const una = { ...scheda(), sezioni: [scheda().sezioni[0]] }
    expect(eliminaSezione(una, 0).sezioni).toHaveLength(1)
  })
})

describe('derivaSezioni ed errori', () => {
  it('segnala il corpo vuoto quando la pre-sezione dopo copre tutta la sezione (R4.8)', () => {
    const s = impostaPre(scheda(), 2, 10.5)
    expect(derivaSezioni(s)[1]).toMatchObject({ inizio_s: 10.5, fine_s: 10.5, vuota: true })
  })

  it('elenca i problemi in italiano', () => {
    expect(errori(scheda())).toEqual([])
    expect(errori(rinomina(scheda(), 1, 'B'))).toContain('Due sezioni si chiamano "B".')
    expect(errori(rinomina(scheda(), 1, ' '))).toContain('Una sezione non ha nome.')
    expect(errori(rinomina(scheda(), 1, 'end'))).toContain('END è la fine del brano: scegli un altro nome.')
    const senzaBpm = { ...scheda(), griglia: fissa(0, 0, 4) }
    expect(errori(senzaBpm)).toContain('I BPM devono essere più di zero.')
  })
})

describe('saltaAlDoppioClic', () => {
  it('sposta la testina se il brano dell\'editor suona o è in pausa', () => {
    expect(saltaAlDoppioClic({ brano: { id: 'a' }, trasporto: 'suona' }, 'a')).toBe(true)
    expect(saltaAlDoppioClic({ brano: { id: 'a' }, trasporto: 'pausa' }, 'a')).toBe(true)
  })

  it('non tocca la riproduzione se il brano è fermo, in caricamento o è un altro', () => {
    expect(saltaAlDoppioClic({ brano: { id: 'a' }, trasporto: 'fermo' }, 'a')).toBe(false)
    expect(saltaAlDoppioClic({ brano: { id: 'a' }, trasporto: 'caricamento' }, 'a')).toBe(false)
    expect(saltaAlDoppioClic({ brano: { id: 'b' }, trasporto: 'suona' }, 'a')).toBe(false)
    expect(saltaAlDoppioClic({ brano: null, trasporto: 'fermo' }, 'a')).toBe(false)
  })
})

describe('conGrigliaProposta', () => {
  it('prende solo la griglia dell\'analisi: sezioni, END e dissolvenze restano quelle della bozza', () => {
    const bozza = { ...scheda(), griglia: null, fine_s: 90 }
    const analisi = { ...scheda(), griglia: fissa(178, 0.72, 4), sezioni: [] }
    expect(conGrigliaProposta(bozza, analisi)).toEqual({ ...bozza, griglia: analisi.griglia })
  })

  it('senza griglia dall\'analisi parte da 120 BPM, da regolare a mano', () => {
    const bozza = { ...scheda(), griglia: null }
    expect(conGrigliaProposta(bozza, { ...scheda(), griglia: null }).griglia).toEqual(fissa(120, 0, 4))
  })
})

describe('grigliaPerIlClic', () => {
  it('passa al clic la griglia della bozza, o nessuna griglia', () => {
    const g = fissa(108, 90.5504, 3)
    expect(grigliaPerIlClic(g)).toEqual(g)
    expect(grigliaPerIlClic(null)).toBeNull()
  })

  it('non manda una griglia a metà di una correzione', () => {
    expect(grigliaPerIlClic(fissa(0, 0, 4))).toBeUndefined()
    expect(grigliaPerIlClic(fissa(120, -1, 4))).toBeUndefined()
    expect(grigliaPerIlClic(fissa(120, 0, 0))).toBeUndefined()
    expect(grigliaPerIlClic(fissa(120, 0, 2.5))).toBeUndefined()
    const secondoSbagliato = { prima_battuta_s: 0, marcatori: [...fissa(120, 0, 4).marcatori, { battuta: 4, bpm: 0, battiti: 4, graduale: false }] }
    expect(grigliaPerIlClic(secondoSbagliato)).toBeUndefined()
    const fuoriOrdine = { prima_battuta_s: 0, marcatori: [...fissa(120, 0, 4).marcatori, { battuta: 0, bpm: 90, battiti: 4, graduale: false }] }
    expect(grigliaPerIlClic(fuoriOrdine)).toBeUndefined()
  })
})

describe('salto netto o con dissolvenza', () => {
  it('netto è la dissolvenza minima che non fa click', () => {
    expect(saltoNetto(SALTO_NETTO_MS)).toBe(true)
    expect(saltoNetto(0)).toBe(true)
    expect(saltoNetto(1000)).toBe(false)
  })

  it('passando a netto e tornando indietro riprende la dissolvenza di prima', () => {
    const netta = conSalto(scheda(), 'netto', 800)
    expect(netta.dissolvenze_ms).toEqual({ salto: SALTO_NETTO_MS, loop: 30 })
    expect(conSalto(netta, 'dissolvenza', 800).dissolvenze_ms.salto).toBe(800)
    expect(conSalto(netta, 'dissolvenza', SALTO_NETTO_MS).dissolvenze_ms.salto).toBe(1000)
    // tornando alla dissolvenza da netto, senza un valore di prima: quello delle Impostazioni
    expect(conSalto(netta, 'dissolvenza', SALTO_NETTO_MS, 400).dissolvenze_ms.salto).toBe(400)
  })
})

describe('passoCursore', () => {
  const g = fissa(120, 0.5, 4) // battuta 2 s, battito 0,5 s

  it('salta alla battuta dopo o prima', () => {
    expect(passoCursore(3.2, g, 1, 'battuta', 100)).toBeCloseTo(4.5)
    expect(passoCursore(3.2, g, -1, 'battuta', 100)).toBeCloseTo(2.5)
    expect(passoCursore(2.5, g, -1, 'battuta', 100)).toBeCloseTo(0.5)
    expect(passoCursore(2.5, g, 1, 'battuta', 100)).toBeCloseTo(4.5)
  })

  it('con Maiuscolo salta di un battito', () => {
    expect(passoCursore(3.2, g, 1, 'battito', 100)).toBeCloseTo(3.5)
    expect(passoCursore(3.5, g, -1, 'battito', 100)).toBeCloseTo(3.0)
  })

  it('resta tra 0 e la fine del brano', () => {
    expect(passoCursore(0.2, g, -1, 'battuta', 100)).toBe(0)
    expect(passoCursore(99.9, g, 1, 'battuta', 100)).toBe(100)
  })

  it('senza griglia: un secondo, o un decimo con Maiuscolo', () => {
    expect(passoCursore(3.2, null, 1, 'battuta', 100)).toBeCloseTo(4.2)
    expect(passoCursore(3.2, null, -1, 'battito', 100)).toBeCloseTo(3.1)
  })
})

describe('selezioneVicina', () => {
  it('scorre le sezioni e arriva a END', () => {
    expect(selezioneVicina(null, 3, 1)).toBe(0)
    expect(selezioneVicina(0, 3, 1)).toBe(1)
    expect(selezioneVicina(2, 3, 1)).toBe('fine')
    expect(selezioneVicina('fine', 3, 1)).toBe('fine')
    expect(selezioneVicina('fine', 3, -1)).toBe(2)
    expect(selezioneVicina(0, 3, -1)).toBe(0)
    expect(selezioneVicina(null, 3, -1)).toBe('fine')
  })
})

describe('sezioneCheSuona', () => {
  const lettore = (trasporto: 'fermo' | 'caricamento' | 'suona' | 'pausa', posizione_s: number, id = 'x') => ({
    brano: { id },
    trasporto,
    posizione_s,
  })

  it('è la sezione della bozza in cui sta la testina, mentre suona e in pausa', () => {
    expect(sezioneCheSuona(lettore('suona', 12), 'x', scheda())).toBe(1)
    expect(sezioneCheSuona(lettore('pausa', 25), 'x', scheda())).toBe(2)
    expect(sezioneCheSuona(lettore('suona', 0), 'x', scheda())).toBe(0)
  })

  it('nella coda dopo la fine è END', () => {
    const s = { ...scheda(), fine_s: 90 }
    expect(sezioneCheSuona(lettore('suona', 95), 'x', s)).toBe('fine')
  })

  it('nessuna se il lettore è fermo, sta caricando o suona un altro brano', () => {
    expect(sezioneCheSuona(lettore('fermo', 12), 'x', scheda())).toBeNull()
    expect(sezioneCheSuona(lettore('caricamento', 12), 'x', scheda())).toBeNull()
    expect(sezioneCheSuona(lettore('suona', 12, 'altro'), 'x', scheda())).toBeNull()
    expect(sezioneCheSuona({ brano: null, trasporto: 'suona', posizione_s: 12 }, 'x', scheda())).toBeNull()
  })
})

describe('tratto e punti sospetti', () => {
  const sospetto = (inizio_s: number, tipo: Sospetto['tipo'] = 'cambio', fine_s = inizio_s): Sospetto => ({
    inizio_s,
    fine_s,
    tipo,
    nota: tipo,
  })

  it('il punto sospetto dopo o prima del cursore, senza restare fermi su quello dove si è', () => {
    const elenco = [sospetto(10), sospetto(30), sospetto(50)]
    expect(sospettoVicino(elenco, 0, 1)?.inizio_s).toBe(10)
    expect(sospettoVicino(elenco, 10, 1)?.inizio_s).toBe(30)
    expect(sospettoVicino(elenco, 30, -1)?.inizio_s).toBe(10)
    expect(sospettoVicino(elenco, 50, 1)).toBeNull()
    expect(sospettoVicino([], 0, 1)).toBeNull()
  })

  it('analizzare un tratto sostituisce i sospetti del tratto e quelli delle sezioni, gli altri restano', () => {
    const vecchi = [sospetto(5), sospetto(12, 'battuta', 14), sospetto(40), sospetto(20, 'sezione')]
    const nuovi = [sospetto(15, 'cambio'), sospetto(33, 'sezione')]
    expect(conSospettiDelTratto(vecchi, nuovi, 10, 30).map((s) => [s.inizio_s, s.tipo])).toEqual([
      [5, 'cambio'],
      [15, 'cambio'],
      [33, 'sezione'],
      [40, 'cambio'],
    ])
  })

  it('battute nel tratto: quante ne stanno con la griglia di adesso, almeno una', () => {
    expect(battuteNelTratto(fissa(120, 0, 4), 4.1, 12.05)).toBe(4)
    expect(battuteNelTratto(fissa(120, 0, 4), 4, 4.3)).toBe(1)
  })
})

describe('giro e transizione per sezione', () => {
  it('il giro del brano si imposta e, assente, vale 1 per chi lo legge', () => {
    expect(scheda().giro_battute).toBeUndefined()
    expect(impostaGiroBrano(scheda(), 2).giro_battute).toBe(2)
  })

  it('un campo di sezione impostato si legge, «come il brano» lo toglie dal JSON', () => {
    const con = impostaGiroSezione(impostaDissolvenzaSezione(scheda(), 1, 250), 1, 4)
    expect(con.sezioni[1]).toMatchObject({ giro_battute: 4, dissolvenza_ms: 250 })
    const senza = impostaGiroSezione(impostaDissolvenzaSezione(con, 1, null), 1, null)
    expect('giro_battute' in senza.sezioni[1]).toBe(false)
    expect('dissolvenza_ms' in senza.sezioni[1]).toBe(false)
    expect(JSON.stringify(senza)).toBe(JSON.stringify(scheda()))
  })

  it('le altre sezioni non cambiano', () => {
    const con = impostaDissolvenzaSezione(scheda(), 1, 0)
    expect(con.sezioni[0]).toEqual(scheda().sezioni[0])
    expect(con.sezioni[2]).toEqual(scheda().sezioni[2])
  })

  it('transizione: assente è come il brano, 0 è netta, oltre è dissolvenza', () => {
    const s = scheda().sezioni[0]
    expect(transizioneSezione(s)).toBe('brano')
    expect(transizioneSezione({ ...s, dissolvenza_ms: 0 })).toBe('netta')
    expect(transizioneSezione({ ...s, dissolvenza_ms: 300 })).toBe('dissolvenza')
  })

  it('«dissolvenza» parte dal valore del brano, o dal predefinito se il brano è netto', () => {
    expect(dissolvenzaDiPartenza(scheda(), 400)).toBe(1000)
    const netto = conSalto(scheda(), 'netto', 1000)
    expect(dissolvenzaDiPartenza(netto, 400)).toBe(400)
  })

  it('errori: giro intero da 1, dissolvenza intera da 0, in italiano', () => {
    expect(errori(impostaGiroBrano(scheda(), 0))).toContain('Il giro del brano deve essere un numero intero di battute, da 1 in su.')
    expect(errori(impostaGiroBrano(scheda(), 1.5))).toContain('Il giro del brano deve essere un numero intero di battute, da 1 in su.')
    expect(errori(impostaGiroSezione(scheda(), 1, 0))).toContain('Il giro di A deve essere un numero intero di battute, da 1 in su.')
    expect(errori(impostaDissolvenzaSezione(scheda(), 1, -5))).toContain('La dissolvenza di A deve essere un numero intero di millisecondi, da 0 in su.')
    expect(errori(impostaGiroSezione(impostaDissolvenzaSezione(impostaGiroBrano(scheda(), 2), 1, 0), 2, 3))).toEqual([])
  })

  it('un campo numerico a metà digitazione (vuoto, decimale, sotto il minimo) non cambia la bozza', () => {
    expect(leggiIntero('4', 1)).toBe(4)
    expect(leggiIntero('0', 0)).toBe(0)
    expect(leggiIntero('', 1)).toBeNull()
    expect(leggiIntero('0', 1)).toBeNull()
    expect(leggiIntero('1.5', 1)).toBeNull()
    expect(leggiIntero('-3', 0)).toBeNull()
  })

  it('passano dalla cronologia: annulla e ripeti, un gesto sul campo è una voce sola', () => {
    let c = inizia(scheda())
    c = fai(c, impostaGiroBrano(corrente(c), 2), 'Giro del brano', 'giro-1')
    c = fai(c, impostaGiroBrano(corrente(c), 4), 'Giro del brano', 'giro-1')
    c = fai(c, impostaDissolvenzaSezione(corrente(c), 1, 0), 'Transizione di A')
    expect(c.voci).toHaveLength(3)
    c = annulla(c)
    expect(corrente(c).sezioni[1].dissolvenza_ms).toBeUndefined()
    expect(corrente(c).giro_battute).toBe(4)
    c = annulla(c)
    expect(corrente(c).giro_battute).toBeUndefined()
    c = ripeti(ripeti(c))
    expect(corrente(c).sezioni[1].dissolvenza_ms).toBe(0)
  })
})
