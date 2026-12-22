import { describe, expect, it } from 'vitest'
import type { Soundboard, Suono } from './soundboard'
import {
  applicaRilascio,
  chiaveRilascio,
  etichettaGesto,
  spostaConFrecce,
  trovaRilascio,
  type Bersaglio,
} from './trascina-soundboard'

const suono = (id: string, gruppo: string, tasto: string | null = null): Suono => ({
  id,
  nome: id.toUpperCase(),
  tipo: 'colpo',
  gruppo,
  varianti: [{ file: `${id}.wav`, durata_s: 1 }],
  volume: 0.8,
  dissolvenza_ms: 0,
  tasto,
})

const tavola = (suoni: Suono[]): Soundboard => ({
  id: 'sb',
  nome: 'Prova',
  ambientazione: null,
  gruppi: ['Uno', 'Due'],
  suoni,
  scene: [],
  ducking: true,
})

const ids = (t: Soundboard, gruppo?: string) =>
  t.suoni.filter((s) => !gruppo || s.gruppo === gruppo).map((s) => s.id)

/** Riquadri larghi 100 e alti 80, a passo 110, cinque per riga: «Uno» in alto, «Due» a y=300. */
const rett = (colonna: number, y: number) => ({ left: colonna * 110, top: y, right: colonna * 110 + 100, bottom: y + 80 })
const bersagli: Bersaglio[] = [
  { tipo: 'suono', id: 'a', gruppo: 'Uno', rett: rett(0, 0) },
  { tipo: 'suono', id: 'b', gruppo: 'Uno', rett: rett(1, 0) },
  { tipo: 'suono', id: 'c', gruppo: 'Uno', rett: rett(2, 0) },
  { tipo: 'vuota', gruppo: 'Uno', rett: rett(3, 0) },
  { tipo: 'testa', gruppo: 'Uno', rett: { left: 0, top: -40, right: 540, bottom: -10 } },
  { tipo: 'suono', id: 'd', gruppo: 'Due', rett: rett(0, 300) },
  { tipo: 'vuota', gruppo: 'Due', rett: rett(1, 300) },
  { tipo: 'testa', gruppo: 'Due', rett: { left: 0, top: 260, right: 540, bottom: 290 } },
  { tipo: 'scena', id: 'sc', rett: { left: 600, top: 0, right: 700, bottom: 30 } },
]

describe('dove cade il puntatore', () => {
  it('al centro di un riquadro scambia', () => {
    expect(trovaRilascio(160, 40, bersagli, false)).toEqual({ tipo: 'scambia', con: 'b' })
  })

  it('nel quarto sinistro o destro di un riquadro sta tra lui e il vicino', () => {
    expect(trovaRilascio(120, 40, bersagli, false)).toEqual({ tipo: 'inserisci', riferimento: 'b', prima: true })
    expect(trovaRilascio(200, 40, bersagli, false)).toEqual({ tipo: 'inserisci', riferimento: 'b', prima: false })
  })

  it('con Alt anche il centro è un inserimento (una copia non scambia)', () => {
    expect(trovaRilascio(160, 40, bersagli, true)).toEqual({ tipo: 'inserisci', riferimento: 'b', prima: false })
  })

  it('su una cella vuota va in fondo al gruppo', () => {
    expect(trovaRilascio(380, 40, bersagli, false)).toEqual({ tipo: 'in-fondo', gruppo: 'Uno', da: 'vuota' })
  })

  it("sull'intestazione di un gruppo va in fondo a quel gruppo", () => {
    expect(trovaRilascio(100, 275, bersagli, false)).toEqual({ tipo: 'in-fondo', gruppo: 'Due', da: 'testa' })
  })

  it('su una scena la sceglie', () => {
    expect(trovaRilascio(650, 10, bersagli, false)).toEqual({ tipo: 'scena', scena: 'sc' })
  })

  it('il margine fuori dal bordo conta, oltre no', () => {
    expect(trovaRilascio(103, 40, bersagli, false)).toEqual({ tipo: 'inserisci', riferimento: 'a', prima: false })
    expect(trovaRilascio(50, 84, bersagli, false)).toEqual({ tipo: 'scambia', con: 'a' })
    expect(trovaRilascio(50, 86, bersagli, false)).toBeNull()
  })

  it('in mezzo al vuoto non c\'è nessun bersaglio', () => {
    expect(trovaRilascio(300, 150, bersagli, false)).toBeNull()
  })

  it('chiave ed etichetta distinguono i gesti', () => {
    const a = trovaRilascio(160, 40, bersagli, false)
    const b = trovaRilascio(160, 40, bersagli, true)
    expect(chiaveRilascio(a)).not.toBe(chiaveRilascio(b))
    expect(chiaveRilascio(null)).toBe('')
    expect(etichettaGesto(a, false)).toBe('Scambia')
    expect(etichettaGesto(b, true)).toBe('Duplica qui')
    expect(etichettaGesto({ tipo: 'inserisci', riferimento: 'b', prima: true }, false)).toBe('Sposta qui')
    expect(etichettaGesto({ tipo: 'in-fondo', gruppo: 'Uno', da: 'vuota' }, false)).toBe('Sposta in fondo al gruppo')
    expect(etichettaGesto({ tipo: 'in-fondo', gruppo: 'Due', da: 'testa' }, true)).toBe('Duplica in «Due»')
    expect(etichettaGesto({ tipo: 'scena', scena: 'sc' }, false)).toBe('Aggiungi alla scena')
    expect(etichettaGesto(null, true)).toBe('Duplica')
    expect(etichettaGesto(null, false)).toBe('')
  })
})

describe('il rilascio cambia la soundboard', () => {
  const t = tavola([suono('a', 'Uno', '1'), suono('b', 'Uno', '2'), suono('c', 'Uno', '3'), suono('d', 'Due', '4')])

  it('scambiare due riquadri li fa cambiare posto, e il tasto resta al suono', () => {
    const r = applicaRilascio(t, 'a', { tipo: 'scambia', con: 'c' }, false)!
    expect(ids(r.tavola, 'Uno')).toEqual(['c', 'b', 'a'])
    expect(r.tavola.suoni.find((s) => s.id === 'a')?.tasto).toBe('1')
    expect(r.id).toBe('a')
    expect(r.etichetta).toBe('Scambia «A» e «C»')
  })

  it('scambiare tra gruppi cambia il gruppo di entrambi', () => {
    const r = applicaRilascio(t, 'a', { tipo: 'scambia', con: 'd' }, false)!
    expect(r.tavola.suoni.find((s) => s.id === 'a')?.gruppo).toBe('Due')
    expect(r.tavola.suoni.find((s) => s.id === 'd')?.gruppo).toBe('Uno')
  })

  it('inserire dopo un riquadro che sta più avanti lo sposta oltre di lui', () => {
    const r = applicaRilascio(t, 'a', { tipo: 'inserisci', riferimento: 'b', prima: false }, false)!
    expect(ids(r.tavola, 'Uno')).toEqual(['b', 'a', 'c'])
    expect(r.etichetta).toBe('Sposta «A»')
  })

  it('inserire prima di un riquadro che sta più indietro', () => {
    const r = applicaRilascio(t, 'c', { tipo: 'inserisci', riferimento: 'a', prima: true }, false)!
    expect(ids(r.tavola, 'Uno')).toEqual(['c', 'a', 'b'])
  })

  it('inserire tra due riquadri di un altro gruppo cambia il gruppo', () => {
    const r = applicaRilascio(t, 'a', { tipo: 'inserisci', riferimento: 'd', prima: true }, false)!
    expect(ids(r.tavola, 'Due')).toEqual(['a', 'd'])
    expect(r.tavola.suoni.find((s) => s.id === 'a')?.tasto).toBe('1')
    expect(r.etichetta).toBe('Sposta «A» in «Due»')
  })

  it('inserire dove già sta non cambia niente', () => {
    const r = applicaRilascio(t, 'b', { tipo: 'inserisci', riferimento: 'a', prima: false }, false)!
    expect(r.tavola).toBe(t)
  })

  it('su una cella vuota va in fondo al suo gruppo', () => {
    const r = applicaRilascio(t, 'a', { tipo: 'in-fondo', gruppo: 'Uno', da: 'vuota' }, false)!
    expect(ids(r.tavola, 'Uno')).toEqual(['b', 'c', 'a'])
  })

  it("sull'intestazione del suo stesso gruppo non cambia niente, su un altro lo sposta in fondo", () => {
    expect(applicaRilascio(t, 'a', { tipo: 'in-fondo', gruppo: 'Uno', da: 'testa' }, false)!.tavola).toBe(t)
    const r = applicaRilascio(t, 'a', { tipo: 'in-fondo', gruppo: 'Due', da: 'testa' }, false)!
    expect(ids(r.tavola, 'Due')).toEqual(['d', 'a'])
  })

  it('con Alt duplica: l\'originale resta, la copia ha un tasto libero e va nel posto scelto', () => {
    const r = applicaRilascio(t, 'a', { tipo: 'inserisci', riferimento: 'c', prima: false }, true, 'copia')!
    expect(ids(r.tavola, 'Uno')).toEqual(['a', 'b', 'c', 'copia'])
    expect(r.id).toBe('copia')
    const copia = r.tavola.suoni.find((s) => s.id === 'copia')!
    expect(copia.nome).toBe('A copia')
    expect(copia.tasto).not.toBeNull()
    expect(['1', '2', '3', '4']).not.toContain(copia.tasto)
    expect(r.etichetta).toBe('Duplica «A»')
  })

  it('con Alt su un gruppo la copia va in fondo a quel gruppo', () => {
    const r = applicaRilascio(t, 'a', { tipo: 'in-fondo', gruppo: 'Due', da: 'testa' }, true, 'copia')!
    expect(ids(r.tavola, 'Due')).toEqual(['d', 'copia'])
    expect(ids(r.tavola, 'Uno')).toEqual(['a', 'b', 'c'])
  })

  it('con Alt prima del primo, la copia sta in testa', () => {
    const r = applicaRilascio(t, 'b', { tipo: 'inserisci', riferimento: 'a', prima: true }, true, 'copia')!
    expect(ids(r.tavola, 'Uno')).toEqual(['copia', 'a', 'b', 'c'])
  })

  it('una scena non cambia la soundboard: ci pensa chi la chiama', () => {
    expect(applicaRilascio(t, 'a', { tipo: 'scena', scena: 'sc' }, false)).toBeNull()
  })

  it('un suono che non c\'è non cambia niente', () => {
    expect(applicaRilascio(t, 'zzz', { tipo: 'scambia', con: 'a' }, false)!.tavola).toBe(t)
  })
})

describe('Alt+Maiusc+frecce', () => {
  const t = tavola([suono('a', 'Uno'), suono('b', 'Uno'), suono('c', 'Uno'), suono('d', 'Due'), suono('e', 'Due')])

  it('a destra, nello stesso gruppo, scambia col vicino', () => {
    const r = spostaConFrecce(t, 'a', 'destra', 5)!
    expect(ids(r.tavola, 'Uno')).toEqual(['b', 'a', 'c'])
    expect(r.id).toBe('a')
  })

  it('a destra dall\'ultimo di un gruppo entra in testa al successivo', () => {
    const r = spostaConFrecce(t, 'c', 'destra', 5)!
    expect(ids(r.tavola, 'Uno')).toEqual(['a', 'b'])
    expect(ids(r.tavola, 'Due')).toEqual(['c', 'd', 'e'])
  })

  it('a sinistra dal primo di un gruppo entra in coda al precedente', () => {
    const r = spostaConFrecce(t, 'd', 'sinistra', 5)!
    expect(ids(r.tavola, 'Uno')).toEqual(['a', 'b', 'c', 'd'])
    expect(ids(r.tavola, 'Due')).toEqual(['e'])
  })

  it('in giù passa al gruppo sotto, alla colonna del vicino', () => {
    const r = spostaConFrecce(t, 'b', 'giu', 5)!
    expect(r.tavola.suoni.find((s) => s.id === 'b')?.gruppo).toBe('Due')
  })

  it('con più colonne, in giù scambia con quello sotto', () => {
    const r = spostaConFrecce(t, 'a', 'giu', 2)!
    expect(ids(r.tavola, 'Uno')).toEqual(['c', 'b', 'a'])
  })

  it('al bordo non cambia niente', () => {
    expect(spostaConFrecce(t, 'a', 'sinistra', 5)).toBeNull()
    expect(spostaConFrecce(t, 'e', 'destra', 5)).toBeNull()
    expect(spostaConFrecce(t, 'zzz', 'destra', 5)).toBeNull()
  })
})
