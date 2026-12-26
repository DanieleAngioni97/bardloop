import { describe, expect, it } from 'vitest'
import { battutaIn, inizioBattuta, fissa, type Griglia } from './tempo'
import { etichettaTolto, type Scheda } from './editor'
import { applicaVoceMenuOnda, contestoEstensioni, vociMenuOnda, type ContestoMenuOnda } from './menu-onda'

// 120 BPM in 4/4: una battuta dura 2 s, la battuta n comincia a 0,5 + 2n
const scheda = (griglia: Griglia | null = fissa(120, 0.5, 4)): Scheda => ({
  versione_formato: 2,
  file: 'a.mp3',
  titolo: 'A',
  durata_s: 100,
  fine_s: 100,
  griglia,
  dissolvenze_ms: { salto: 1000, loop: 30 },
  sezioni: [
    { nome: 'INTRO', inizio_s: 0, pre_s: null, a_fine: 'prosegui' },
    { nome: 'A', inizio_s: 10.5, pre_s: null, a_fine: 'loop' },
  ],
})

const contesto = (extra: Partial<ContestoMenuOnda> = {}): ContestoMenuOnda => ({
  t: 30.2,
  scheda: scheda(),
  agganciaAttivo: false,
  tratto: null,
  rombo: null,
  sezione: null,
  caricamento: false,
  occupato: false,
  battuteTratto: null,
  ...extra,
})

const ids = (c: ContestoMenuOnda) => vociMenuOnda(c).map((v) => v.id)
const voce = (c: ContestoMenuOnda, id: string) => vociMenuOnda(c).find((v) => v.id === id)

const dueMarcatori = (seconda: number): Griglia => ({
  prima_battuta_s: 0.5,
  marcatori: [
    { battuta: 0, bpm: 120, battiti: 4, graduale: false },
    { battuta: seconda, bpm: 90, battiti: 4, graduale: false },
  ],
})

describe('vociMenuOnda', () => {
  it('su un punto qualsiasi: ascolta, marcatore, uno, sezione, tutte attive con la griglia', () => {
    const voci = vociMenuOnda(contesto())
    expect(voci.map((v) => v.id)).toEqual(['ascolta', 'marcatore', 'uno', 'sezione'])
    expect(voci.every((v) => v.attiva && v.motivo === undefined)).toBe(true)
  })

  it('le voci che hanno una scorciatoia dicono quale: nuova sezione e togli marcatore', () => {
    const c = contesto({ rombo: 2 })
    expect(voce(c, 'sezione')?.scorciatoia).toBe('nuova-sezione')
    expect(voce(c, 'togli-marcatore')?.scorciatoia).toBe('elimina-sezione')
    for (const id of ['ascolta', 'marcatore', 'uno']) expect(voce(c, id)?.scorciatoia, id).toBeUndefined()
  })

  it('«Ascolta da qui» dice dove parte: la battuta con la griglia, i minuti senza', () => {
    // 30,2 s a 120 BPM, primo uno a 0,5 s: battuta 14, secondo battito
    expect(voce(contesto({ t: 30.2 }), 'ascolta')?.dettaglio).toBe('battuta 14.4')
    expect(voce(contesto({ t: 30.2, scheda: scheda(null) }), 'ascolta')?.dettaglio).toBe('0:30')
  })

  it("senza griglia il marcatore e «L'uno è qui» restano ma spenti, con il motivo", () => {
    const c = contesto({ scheda: scheda(null) })
    for (const id of ['marcatore', 'uno']) {
      expect(voce(c, id)?.attiva).toBe(false)
      expect(voce(c, id)?.motivo).toMatch(/griglia/i)
    }
    expect(voce(c, 'ascolta')?.attiva).toBe(true)
    expect(voce(c, 'sezione')?.attiva).toBe(true)
  })

  it('le voci del tratto compaiono solo se il clic è dentro il tratto', () => {
    const tratto = { da: 10, a: 20 }
    expect(ids(contesto({ tratto, t: 15 }))).toEqual(expect.arrayContaining(['bpm-tratto', 'rampa', 'analizza-tratto']))
    for (const t of [9.9, 20.1, 50]) {
      const fuori = ids(contesto({ tratto, t }))
      expect(fuori).not.toContain('bpm-tratto')
      expect(fuori).not.toContain('rampa')
      expect(fuori).not.toContain('analizza-tratto')
    }
    // gli estremi sono dentro
    expect(ids(contesto({ tratto, t: 10 }))).toContain('rampa')
    expect(ids(contesto({ tratto, t: 20 }))).toContain('rampa')
    // senza tratto, niente
    expect(ids(contesto({ tratto: null, t: 15 }))).not.toContain('rampa')
  })

  it('le voci del tratto senza griglia sono spente con il motivo', () => {
    const c = contesto({ scheda: scheda(null), tratto: { da: 10, a: 20 }, t: 15 })
    for (const id of ['bpm-tratto', 'rampa', 'analizza-tratto']) {
      expect(voce(c, id)?.attiva).toBe(false)
      expect(voce(c, id)?.motivo).toMatch(/griglia/i)
    }
  })

  it("«Analizza questo tratto» è spenta mentre un'analisi è in corso", () => {
    const c = contesto({ tratto: { da: 10, a: 20 }, t: 15, occupato: true })
    expect(voce(c, 'analizza-tratto')?.attiva).toBe(false)
    expect(voce(c, 'analizza-tratto')?.motivo).toBeTruthy()
    expect(voce(c, 'rampa')?.attiva).toBe(true)
  })

  it("«Togli marcatore» c'è solo su un rombo; il primo non si toglie", () => {
    const g = dueMarcatori(4)
    expect(ids(contesto({ scheda: scheda(g), rombo: null }))).not.toContain('togli-marcatore')
    expect(voce(contesto({ scheda: scheda(g), rombo: 4 }), 'togli-marcatore')?.attiva).toBe(true)
    const primo = voce(contesto({ scheda: scheda(g), rombo: 0 }), 'togli-marcatore')
    expect(primo?.attiva).toBe(false)
    expect(primo?.motivo).toBeTruthy()
  })

  it('«Ascolta da qui» è spenta mentre il brano si carica', () => {
    const c = contesto({ caricamento: true })
    expect(voce(c, 'ascolta')?.attiva).toBe(false)
    expect(voce(c, 'ascolta')?.motivo).toMatch(/carica/i)
    expect(voce(contesto(), 'ascolta')?.attiva).toBe(true)
  })

  it("il marcatore va sulla battuta più vicina; dove ce n'è già uno o sulla 0 è spento", () => {
    expect(voce(contesto({ t: 12.4 }), 'marcatore')?.dettaglio).toBe('battuta 6')
    expect(voce(contesto({ scheda: scheda(dueMarcatori(6)), t: 12.4 }), 'marcatore')?.attiva).toBe(false)
    expect(voce(contesto({ t: 1 }), 'marcatore')?.attiva).toBe(false)
  })

  it("la sezione non si può iniziare su un'altra sezione né fuori dal brano", () => {
    expect(voce(contesto({ t: 10.5 }), 'sezione')?.attiva).toBe(false)
    expect(voce(contesto({ t: 10.5 }), 'sezione')?.motivo).toBeTruthy()
    expect(voce(contesto({ t: 0 }), 'sezione')?.attiva).toBe(false)
    expect(voce(contesto({ t: 99 }), 'sezione')?.attiva).toBe(true)
  })

  it('«Rinomina» c\'è solo sul segnaposto di una sezione, con il nome e il tasto Invio', () => {
    expect(ids(contesto({ sezione: null }))).not.toContain('rinomina-sezione')
    const v = voce(contesto({ sezione: 1 }), 'rinomina-sezione')
    expect(v?.etichetta).toBe('Rinomina')
    expect(v?.dettaglio).toBe('A')
    expect(v?.attiva).toBe(true)
    expect(v?.scorciatoia).toBe('rinomina-sezione')
    // le altre voci restano
    expect(ids(contesto({ sezione: 1 }))).toEqual(expect.arrayContaining(['ascolta', 'marcatore', 'uno', 'sezione']))
  })

  it('«Rinomina» ignora una sezione che non c\'è più', () => {
    expect(ids(contesto({ sezione: 7 }))).not.toContain('rinomina-sezione')
  })

  it('i gruppi, in ordine, separano ascolto, azioni sulla griglia, tratto e rombo', () => {
    const gruppi = vociMenuOnda(contesto({ tratto: { da: 10, a: 40 }, rombo: 4, sezione: 1 })).map((v) => v.gruppo)
    expect(gruppi).toEqual([...gruppi].sort((a, b) => a - b))
    expect(new Set(gruppi).size).toBeGreaterThanOrEqual(3)
  })
})

describe('applicaVoceMenuOnda', () => {
  it('«Nuova sezione qui» aggiunge una sezione dove si è cliccato, agganciata alla battuta se serve', () => {
    const libera = applicaVoceMenuOnda('sezione', contesto({ t: 30.2 }))
    expect(libera?.scheda.sezioni.map((s) => s.inizio_s)).toEqual([0, 10.5, 30.2])
    expect(libera?.selezionaSezione).toBe(2)
    expect(libera?.etichetta).toBe('Nuova sezione')
    // 30,9 sta tra la battuta a 30,5 e quella a 32,5: più vicino a 30,5
    const agganciata = applicaVoceMenuOnda('sezione', contesto({ t: 30.9, agganciaAttivo: true }))
    expect(agganciata?.scheda.sezioni[2].inizio_s).toBeCloseTo(30.5)
  })

  it('«Nuovo marcatore qui» mette il marcatore sulla battuta più vicina e lo sceglie', () => {
    const r = applicaVoceMenuOnda('marcatore', contesto({ t: 12.4 }))
    expect(r?.scheda.griglia?.marcatori.map((m) => m.battuta)).toEqual([0, 6])
    expect(r?.scegliMarcatore).toBe(6)
    expect(r?.etichetta).toBe('Marcatore sulla battuta 6')
  })

  it("«L'uno è qui» porta una battuta sul battito più vicino al clic", () => {
    const g = applicaVoceMenuOnda('uno', contesto({ t: 3.2 }))?.scheda.griglia
    expect(g).toBeTruthy()
    if (!g) return
    expect(inizioBattuta(g, battutaIn(g, 3.0))).toBeCloseTo(3.0)
  })

  it("«L'uno è qui» ha l'etichetta del pulsante del pannello", () => {
    expect(applicaVoceMenuOnda('uno', contesto({ t: 3.2 }))?.etichetta).toBe("L'uno è qui")
  })

  it('«Togli marcatore» toglie il marcatore sotto il clic', () => {
    const c = contesto({ scheda: scheda(dueMarcatori(4)), rombo: 4 })
    const r = applicaVoceMenuOnda('togli-marcatore', c)
    expect(r?.scheda.griglia?.marcatori.map((m) => m.battuta)).toEqual([0])
    expect(r?.etichetta).toBe(etichettaTolto(4))
    expect(applicaVoceMenuOnda('togli-marcatore', { ...c, rombo: 0 })).toBeNull()
  })

  it('«BPM dal tratto» ricava il tempo dalle battute nel tratto, o dal numero scritto nel campo', () => {
    // da 10,5 (battuta 5) a 19,5 (battuta 9): 4 battute da 4 battiti in 9 s
    const tratto = { da: 10.5, a: 19.5 }
    const r = applicaVoceMenuOnda('bpm-tratto', contesto({ tratto, t: 15 }))
    expect(r?.scheda.griglia?.marcatori.find((x) => x.battuta === 5)?.bpm).toBeCloseTo((4 * 4 * 60) / 9, 3)
    expect(r?.etichetta).toBe('BPM da 4 battute')
    const tre = applicaVoceMenuOnda('bpm-tratto', contesto({ tratto, t: 15, battuteTratto: 3 }))
    expect(tre?.etichetta).toBe('BPM da 3 battute')
    expect(tre?.scheda.griglia?.marcatori.find((x) => x.battuta === 5)?.bpm).toBeCloseTo((3 * 4 * 60) / 9, 3)
  })

  it('le voci che non cambiano la scheda non danno un esito', () => {
    for (const id of ['ascolta', 'rampa', 'analizza-tratto', 'rinomina-sezione'] as const) {
      expect(applicaVoceMenuOnda(id, contesto({ tratto: { da: 10, a: 20 }, t: 15, sezione: 1 }))).toBeNull()
    }
  })
})

describe('contestoEstensioni', () => {
  const apri = () => {}
  const per = (c: ContestoMenuOnda) => contestoEstensioni(c, 'a', apri)

  it('un punto vuoto: il punto cliccato, niente tratto né sezione', () => {
    expect(per(contesto())).toEqual({ branoId: 'a', t: 30.2, tratto: null, sezione: null, apriPannello: apri })
  })

  it('con l\'aggancio acceso il punto cade sulla battuta, come per «Ascolta da qui»', () => {
    // 120 BPM, primo uno a 0,5 s: 30,2 è vicino alla battuta che cade a 30,5
    expect(per(contesto({ agganciaAttivo: true })).t).toBe(30.5)
  })

  it('il tratto c\'è solo se il clic cade dentro', () => {
    const tratto = { da: 20, a: 40 }
    expect(per(contesto({ tratto })).tratto).toEqual(tratto)
    expect(per(contesto({ tratto: { da: 40, a: 50 } })).tratto).toBeNull()
  })

  it('sul segnaposto di una sezione: indice e nome', () => {
    expect(per(contesto({ sezione: 1 })).sezione).toEqual({ indice: 1, nome: 'A' })
  })

  it('una sezione che non c\'è: nessuna sezione', () => {
    expect(per(contesto({ sezione: 7 })).sezione).toBeNull()
  })
})
