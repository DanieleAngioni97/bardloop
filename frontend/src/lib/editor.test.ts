import { describe, expect, it } from 'vitest'
import { fissa, inizioBattuta, type Griglia, type Marcatore } from './tempo'
import { annulla, corrente, fai, inizia, ripeti } from './cronologia'
import type { Sospetto } from '../api'
import { stiraFinoA } from './tempo'
import {
  aggancia,
  agganciaAiConfini,
  battuteNelTratto,
  bersaglioCanc,
  confiniSezione,
  conConfineTratto,
  conGrigliaAzzerata,
  ETICHETTA_AZZERA_GRIGLIA,
  trattoTra,
  trattoAgganciato,
  trattoDelMarcatore,
  etichettaTolto,
  marcatoreRimovibile,
  senzaMarcatore,
  conSospettiDelTratto,
  sospettoVicino,
  aggiungiSezione,
  conAnalisiDelleSezioni,
  conGrigliaProposta,
  derivaSezioni,
  haSezioniProprie,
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
  playEditor,
  saltaAlDoppioClic,
  selezioneVicina,
  sezioneCheSuona,
  spostaSegnaposto,
  suonaDaPunto,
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

describe('playEditor', () => {
  const stato = (id: string | null, trasporto: 'fermo' | 'caricamento' | 'suona' | 'pausa') => ({
    brano: id === null ? null : { id },
    trasporto,
  })

  it('con il brano dell\'editor che suona mostra Pausa e mette in pausa', () => {
    expect(playEditor(stato('a', 'suona'), 'a')).toEqual({ mostra: 'pausa', chiamata: { azione: 'pausa' } })
  })

  it('con il brano dell\'editor in pausa o fermo mostra Play e riprende', () => {
    expect(playEditor(stato('a', 'pausa'), 'a')).toEqual({ mostra: 'play', chiamata: { azione: 'play' } })
    expect(playEditor(stato('a', 'fermo'), 'a')).toEqual({ mostra: 'play', chiamata: { azione: 'play' } })
  })

  it('con il brano dell\'editor in caricamento mostra l\'attesa e non chiama niente', () => {
    expect(playEditor(stato('a', 'caricamento'), 'a')).toEqual({ mostra: 'carico', chiamata: null })
  })

  it.each(['suona', 'pausa', 'fermo', 'caricamento'] as const)(
    'con un altro brano nel lettore (%s) mostra Play e carica il brano dell\'editor',
    (trasporto) => {
      expect(playEditor(stato('b', trasporto), 'a')).toEqual({
        mostra: 'play',
        chiamata: { azione: 'suona-brano', corpo: { id: 'a' } },
      })
    },
  )

  it('con il lettore vuoto carica il brano dell\'editor', () => {
    expect(playEditor(stato(null, 'fermo'), 'a')).toEqual({
      mostra: 'play',
      chiamata: { azione: 'suona-brano', corpo: { id: 'a' } },
    })
  })
})

describe('suonaDaPunto', () => {
  it('chiama una volta sola il lettore con il brano e il punto, qualunque sia il trasporto', () => {
    expect(suonaDaPunto('a', 12.5)).toEqual({ azione: 'suona-da', corpo: { id: 'a', secondi: 12.5 } })
  })

  it('tiene i secondi non tondi e oltre 2^23 campioni a 48000 Hz com\'erano', () => {
    const t = 190.5504166
    expect(t * 48000).toBeGreaterThan(2 ** 23)
    expect(suonaDaPunto('a', t).corpo).toEqual({ id: 'a', secondi: t })
  })

  it('non manda mai secondi negativi, che il server rifiuterebbe', () => {
    expect(suonaDaPunto('a', -0.2).corpo).toEqual({ id: 'a', secondi: 0 })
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

describe('haSezioniProprie', () => {
  const nuova = (): Scheda => ({
    ...scheda(),
    griglia: null,
    sezioni: [{ nome: 'INTRO', inizio_s: 0, pre_s: null, a_fine: 'loop' }],
  })

  it('la scheda nuova, con la sola INTRO di partenza, non ne ha', () => {
    expect(haSezioniProprie(nuova())).toBe(false)
  })

  it('più di una sezione sono dell\'utente', () => {
    expect(haSezioniProprie(scheda())).toBe(true)
  })

  it('una sola sezione cambiata rispetto alla INTRO di partenza è dell\'utente', () => {
    const [intro] = nuova().sezioni
    const cambiate: Partial<(typeof intro)>[] = [
      { nome: 'Strofa' },
      { inizio_s: 3 },
      { pre_s: 0 },
      { a_fine: 'prosegui' },
      { giro_battute: 2 },
      { dissolvenza_ms: 0 },
    ]
    for (const cambio of cambiate) {
      expect(haSezioniProprie({ ...nuova(), sezioni: [{ ...intro, ...cambio }] })).toBe(true)
    }
  })

  it('una scheda con la griglia ma con la sola INTRO di partenza non ha sezioni proprie', () => {
    expect(haSezioniProprie({ ...nuova(), griglia: fissa(120, 0.5, 4) })).toBe(false)
  })
})

describe('conAnalisiDelleSezioni', () => {
  const spostate = (): Scheda => ({
    ...scheda(),
    griglia: fissa(121, 0.7, 4),
    fine_s: 77,
    dissolvenze_ms: { salto: 5, loop: 5 },
    sezioni: scheda().sezioni.map((s) => ({ ...s, inizio_s: s.inizio_s + 0.2, pre_s: s.pre_s === null ? null : s.pre_s + 0.2 })),
  })

  it('prende griglia e sezioni dell\'analisi; END e dissolvenze restano quelli della bozza', () => {
    const bozza = { ...scheda(), note: 'mia' }
    const analisi = spostate()
    expect(conAnalisiDelleSezioni(bozza, analisi)).toEqual({ ...bozza, griglia: analisi.griglia, sezioni: analisi.sezioni })
  })

  it('senza griglia dall\'analisi tiene quella della bozza', () => {
    const bozza = scheda()
    expect(conAnalisiDelleSezioni(bozza, { ...spostate(), griglia: null }).griglia).toEqual(bozza.griglia)
  })

  it('se le sezioni tornano in un numero diverso non le prende: i nomi andrebbero storti', () => {
    const bozza = scheda()
    const analisi = { ...spostate(), sezioni: spostate().sezioni.slice(0, 2) }
    expect(conAnalisiDelleSezioni(bozza, analisi).sezioni).toEqual(bozza.sezioni)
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

describe('tratto agganciato alle battute e ai marcatori', () => {
  const mk = (battuta: number, bpm: number, battiti = 4): Marcatore => ({ battuta, bpm, battiti, graduale: false })
  // prima battuta a 0,8123 s, 120 BPM (2 s a battuta); dalla 4 a 100 BPM (2,4 s); dalla 10 a 90 BPM in 3/4 (2 s)
  const g: Griglia = { prima_battuta_s: 0.8123, marcatori: [mk(0, 120), mk(4, 100), mk(10, 90, 3)] }
  const durata = 100

  it('un clic tra due marcatori sceglie esattamente il tratto tra quei due rombi', () => {
    expect(trattoDelMarcatore(g, 15, durata)).toEqual({ da: inizioBattuta(g, 4), a: inizioBattuta(g, 10) })
    expect(trattoDelMarcatore(g, 3, durata)).toEqual({ da: inizioBattuta(g, 0), a: inizioBattuta(g, 4) })
  })

  it("dopo l'ultimo rombo il tratto arriva alla fine del brano", () => {
    expect(trattoDelMarcatore(g, 30, durata)).toEqual({ da: inizioBattuta(g, 10), a: durata })
  })

  it('prima del primo marcatore non c\'è nessun tratto', () => {
    expect(trattoDelMarcatore(g, 0.3, durata)).toBeNull()
  })

  it('con un solo marcatore il tratto va dal rombo alla fine', () => {
    expect(trattoDelMarcatore(fissa(120, 1.2345, 4), 50, durata)).toEqual({ da: 1.2345, a: durata })
  })

  it("gli estremi trascinati si agganciano all'inizio di battuta più vicino, marcatori compresi", () => {
    const t = trattoAgganciato({ da: 8.9, a: 22.9 }, g, true)
    expect(t.da).toBe(inizioBattuta(g, 4))
    expect(t.a).toBe(inizioBattuta(g, 10))
  })

  it('Maiuscolo (libero) o aggancio spento: il tratto resta com\'è', () => {
    const grezzo = { da: 8.9, a: 22.9 }
    expect(trattoAgganciato(grezzo, g, false)).toEqual(grezzo)
    expect(trattoAgganciato(grezzo, null, true)).toEqual(grezzo)
  })

  it("un trascinamento dentro una battuta sola non si riduce a un tratto vuoto: resta com'è", () => {
    const piccolo = { da: 9.0, a: 9.3 }
    expect(trattoAgganciato(piccolo, g, true)).toEqual(piccolo)
  })

  it('il campo battute si precompila con le battute vere, anche con tempi diversi nel tratto', () => {
    // dalla battuta 0 alla 10: dieci battute, anche se la prima dura 2 s e le altre 2,4 s
    expect(battuteNelTratto(g, inizioBattuta(g, 0), inizioBattuta(g, 10))).toBe(10)
    expect(battuteNelTratto(g, inizioBattuta(g, 4), inizioBattuta(g, 10))).toBe(6)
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

describe('togliere un marcatore di tempo', () => {
  // 120 BPM dal primo uno, 90 BPM dalla battuta 4, 100 BPM dalla battuta 8
  const conMarcatori = (): Scheda => ({
    ...scheda(),
    griglia: {
      prima_battuta_s: 0.5,
      marcatori: [
        { battuta: 0, bpm: 120, battiti: 4, graduale: false },
        { battuta: 4, bpm: 90, battiti: 4, graduale: false },
        { battuta: 8, bpm: 100, battiti: 4, graduale: false },
      ],
    },
  })

  it("si può togliere solo un marcatore che c'è e non è il primo", () => {
    const g = conMarcatori().griglia as Griglia
    expect(marcatoreRimovibile(g, 4)).toBe(true)
    expect(marcatoreRimovibile(g, 8)).toBe(true)
    expect(marcatoreRimovibile(g, 0)).toBe(false)
    expect(marcatoreRimovibile(g, 5)).toBe(false)
    expect(marcatoreRimovibile(g, null)).toBe(false)
    expect(marcatoreRimovibile(null, 4)).toBe(false)
  })

  it('toglie il marcatore e il tempo di quello prima continua', () => {
    const dopo = senzaMarcatore(conMarcatori(), 4)
    expect(dopo.griglia?.marcatori.map((m) => m.battuta)).toEqual([0, 8])
    // la battuta 4 ora cade con il tempo di 120 BPM: 4 battute di 2 s dopo il primo uno
    expect(inizioBattuta(dopo.griglia as Griglia, 4)).toBeCloseTo(0.5 + 4 * 2, 6)
  })

  it('il primo marcatore resta: la bozza è la stessa e il registro non si sporca', () => {
    const b = conMarcatori()
    expect(senzaMarcatore(b, 0)).toBe(b)
    expect(senzaMarcatore(b, 5)).toBe(b)
  })

  it('nel registro ha la sua etichetta e Cmd/Ctrl+Z lo riporta', () => {
    const b = conMarcatori()
    let c = inizia(b)
    c = fai(c, senzaMarcatore(corrente(c), 4), etichettaTolto(4))
    expect(c.voci[c.indice].etichetta).toBe('Tolto il marcatore della battuta 4')
    expect(corrente(c).griglia?.marcatori).toHaveLength(2)
    expect(corrente(annulla(c))).toBe(b)
  })

  it('Canc toglie il marcatore scelto; senza, la sezione selezionata; con il primo scelto, la sezione', () => {
    const g = conMarcatori().griglia
    expect(bersaglioCanc(g, 4, null)).toBe('marcatore')
    expect(bersaglioCanc(g, 4, 1)).toBe('marcatore')
    expect(bersaglioCanc(g, null, 1)).toBe('sezione')
    expect(bersaglioCanc(g, 0, 1)).toBe('sezione')
    expect(bersaglioCanc(g, 0, null)).toBeNull()
    expect(bersaglioCanc(g, null, null)).toBeNull()
    // un marcatore scelto che non c'è più non blocca Canc
    expect(bersaglioCanc(g, 6, 2)).toBe('sezione')
  })
})

describe('azzerare la griglia', () => {
  const analizzata = (): Scheda => ({
    ...scheda(),
    griglia: {
      prima_battuta_s: 1.234,
      marcatori: [
        { battuta: 0, bpm: 97.5, battiti: 3, graduale: true },
        { battuta: 4, bpm: 90, battiti: 3, graduale: false },
        { battuta: 9, bpm: 100, battiti: 4, graduale: false },
      ],
    },
  })

  it('tiene solo il primo marcatore, con il suo tempo e i suoi battiti, e il primo uno a zero', () => {
    const dopo = conGrigliaAzzerata(analizzata())
    expect(dopo.griglia).toEqual({
      prima_battuta_s: 0,
      marcatori: [{ battuta: 0, bpm: 97.5, battiti: 3, graduale: false }],
    })
  })

  it('lascia intatte le sezioni, END e le dissolvenze', () => {
    const b = analizzata()
    const dopo = conGrigliaAzzerata(b)
    expect(dopo.sezioni).toBe(b.sezioni)
    expect(dopo.fine_s).toBe(b.fine_s)
    expect(dopo.dissolvenze_ms).toBe(b.dissolvenze_ms)
  })

  it('una griglia già azzerata, o assente, non cambia la bozza: niente voce nel registro', () => {
    const una = conGrigliaAzzerata(analizzata())
    expect(conGrigliaAzzerata(una)).toBe(una)
    const senza = { ...scheda(), griglia: null }
    expect(conGrigliaAzzerata(senza)).toBe(senza)
  })

  it('nel registro ha la sua etichetta e Cmd/Ctrl+Z riporta marcatori e primo uno', () => {
    const b = analizzata()
    let c = inizia(b)
    c = fai(c, conGrigliaAzzerata(corrente(c)), ETICHETTA_AZZERA_GRIGLIA)
    expect(c.voci[c.indice].etichetta).toBe('Griglia azzerata')
    expect(corrente(annulla(c))).toBe(b)
    expect(corrente(ripeti(annulla(c))).griglia?.marcatori).toHaveLength(1)
  })

  it("dopo l'azzeramento una nuova analisi del brano sostituisce la bozza da capo", () => {
    let c = inizia(analizzata())
    c = fai(c, conGrigliaAzzerata(corrente(c)), ETICHETTA_AZZERA_GRIGLIA)
    const analisi: Scheda = { ...scheda(), griglia: fissa(100, 0.3, 4) }
    c = fai(c, analisi, 'Analisi del brano')
    expect(corrente(c).griglia).toEqual(fissa(100, 0.3, 4))
    expect(c.voci.map((v) => v.etichetta)).toEqual(['Scheda aperta', 'Griglia azzerata', 'Analisi del brano'])
  })
})

describe('il tratto da analizzare', () => {
  it('Maiuscolo+clic: il tratto va dal cursore al punto, in qualunque ordine', () => {
    expect(trattoTra(4, 10, null, false)).toEqual({ da: 4, a: 10 })
    expect(trattoTra(10, 4, null, false)).toEqual({ da: 4, a: 10 })
  })

  it('un punto uguale al cursore non fa un tratto', () => {
    expect(trattoTra(4, 4, null, false)).toBeNull()
  })

  it("il punto cliccato si aggancia alle battute, il cursore resta dov'è", () => {
    // 120 BPM dal primo uno a 0,5 s: le battute cadono a 0,5, 2,5, 4,5…
    const g = fissa(120, 0.5, 4)
    expect(trattoTra(0.5, 4.2, g, true)).toEqual({ da: 0.5, a: 4.5 })
    expect(trattoTra(0.5, 4.2, g, false)).toEqual({ da: 0.5, a: 4.2 })
  })

  it("una sezione ha per confini il suo inizio e l'inizio della successiva, l'ultima arriva a END", () => {
    const b = { ...scheda(), fine_s: 90 }
    expect(confiniSezione(b, 0)).toEqual({ da: 0, a: 10.5 })
    // la pre-sezione di B appartiene a B, ma la musica di A arriva fino all'inizio di B
    expect(confiniSezione(b, 1)).toEqual({ da: 10.5, a: 20.5 })
    expect(confiniSezione(b, 2)).toEqual({ da: 20.5, a: 90 })
  })

  it('inizio e fine si cambiano a numero, con i decimali', () => {
    const t = { da: 10.5, a: 20.5 }
    expect(conConfineTratto(t, 'da', 12.345, 100)).toEqual({ da: 12.345, a: 20.5 })
    expect(conConfineTratto(t, 'a', 31.0625, 100)).toEqual({ da: 10.5, a: 31.0625 })
  })

  it('la distanza minima è ammessa anche quando la sottrazione in virgola mobile la fa sembrare più corta', () => {
    // 10.01 - 10 vale 0.00999999999999979: il valore che il campo accetta non va scartato in silenzio
    const t = { da: 10, a: 20 }
    expect(conConfineTratto(t, 'a', 10.01, 100)).toEqual({ da: 10, a: 10.01 })
    expect(conConfineTratto({ da: 0.1, a: 5 }, 'da', 4.99, 100)).toEqual({ da: 4.99, a: 5 })
    expect(conConfineTratto(t, 'a', 10.005, 100)).toBe(t)
  })

  it("un numero fuori dal brano o che scambia inizio e fine lascia il tratto com'è", () => {
    const t = { da: 10.5, a: 20.5 }
    expect(conConfineTratto(t, 'da', 20.5, 100)).toBe(t)
    expect(conConfineTratto(t, 'da', 25, 100)).toBe(t)
    expect(conConfineTratto(t, 'da', -1, 100)).toBe(t)
    expect(conConfineTratto(t, 'a', 10.5, 100)).toBe(t)
    expect(conConfineTratto(t, 'a', 101, 100)).toBe(t)
    expect(conConfineTratto(t, 'a', Number.NaN, 100)).toBe(t)
  })
})

describe('agganciaAiConfini: il magnete porta la battuta trascinata sul confine di una sezione', () => {
  // Brano C: B a 76,356 s e C a 80,539 s, rampa graduale dalla battuta 35 alla 37
  const g: Griglia = {
    prima_battuta_s: 0.0946,
    marcatori: [
      { battuta: 0, bpm: 110.01261237169327, battiti: 4, graduale: false },
      { battuta: 35, bpm: 113.836, battiti: 4, graduale: true },
      { battuta: 37, bpm: 116, battiti: 4, graduale: false },
    ],
  }
  const confini = [0, 10.979, 76.356, 80.539]

  it('entro la presa il rombo trascinato cade esattamente su C', () => {
    // 20 px al secondo: 8 px di presa sono 0,4 s
    const t = agganciaAiConfini(80.6, confini, 20, true)
    expect(t).toBe(80.539)
    expect(inizioBattuta(stiraFinoA(g, 37, t), 37)).toBeCloseTo(80.539, 6)
  })

  it('fuori dalla presa, o col magnete spento, resta dove lo lasci', () => {
    expect(agganciaAiConfini(81.2, confini, 20, true)).toBe(81.2)
    expect(agganciaAiConfini(80.6, confini, 20, false)).toBe(80.6)
  })
})
