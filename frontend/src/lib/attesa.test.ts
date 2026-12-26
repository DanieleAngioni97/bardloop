import { describe, expect, it } from 'vitest'
import { attesaDaMostrare, contoBattute, quandoDalClic, secondiAlCambio } from './attesa'
import { fissa } from './tempo'

describe('secondiAlCambio', () => {
  it('conta i secondi dalla posizione al confine della battuta', () => {
    expect(secondiAlCambio({ sezione: 2, al_secondo: 20.5 }, 19.0)).toBeCloseTo(1.5)
  })

  it('non va sotto zero e non ha valore finché il motore non indica il confine', () => {
    expect(secondiAlCambio({ sezione: 2, al_secondo: 20.5 }, 21.0)).toBe(0)
    expect(secondiAlCambio({ sezione: 2, al_secondo: null }, 1.0)).toBeNull()
    expect(secondiAlCambio(null, 1.0)).toBeNull()
  })
})

describe('contoBattute', () => {
  // BPM non tondo, prima battuta non a zero, come i brani veri
  const bpm = 90.0187
  const prima = 2.7748
  const battuta = (4 * 60) / bpm
  const griglia = fissa(bpm, prima, 4)
  const inizio = (n: number) => prima + n * battuta
  const campione = (t: number) => Math.round(t * 48000) / 48000
  // il confine di arrivo: la battuta 66 cade a ≈178,7 s, oltre 2^23 campioni a 48000 Hz
  const cambio = campione(inizio(66))
  const attesa = { sezione: 1, al_secondo: cambio }

  it('usa numeri oltre 2^23 campioni a 48000 Hz', () => {
    expect(cambio * 48000).toBeGreaterThan(2 ** 23)
  })

  it('a N battute dal cambio, al primo battito', () => {
    expect(contoBattute(attesa, griglia, campione(inizio(63) + 0.01))).toEqual({ battute: 3, battiti: 4, accesi: 1 })
    expect(contoBattute(attesa, griglia, campione(inizio(60)))).toEqual({ battute: 6, battiti: 4, accesi: 1 })
  })

  it('a metà battuta i battiti passati sono accesi', () => {
    const p = campione(inizio(64) + battuta / 2 + 0.01)
    expect(contoBattute(attesa, griglia, p)).toEqual({ battute: 2, battiti: 4, accesi: 3 })
  })

  it('i battiti si accendono uno alla volta e si riazzerano con la battuta dopo', () => {
    const quarto = battuta / 4
    const accesi = [0, 1, 2, 3].map((k) => contoBattute(attesa, griglia, campione(inizio(64) + k * quarto + 0.01))!.accesi)
    expect(accesi).toEqual([1, 2, 3, 4])
    expect(contoBattute(attesa, griglia, campione(inizio(65) + 0.01))).toEqual({ battute: 1, battiti: 4, accesi: 1 })
  })

  it("all'ultima battuta si vede 1, fino all'ultimo battito pieno", () => {
    const ultimo = campione(inizio(66) - 0.05)
    expect(contoBattute(attesa, griglia, ultimo)).toEqual({ battute: 1, battiti: 4, accesi: 4 })
  })

  it('arrivati al confine non restano battute e i battiti sono tutti accesi', () => {
    expect(contoBattute(attesa, griglia, cambio)).toEqual({ battute: 0, battiti: 4, accesi: 4 })
    expect(contoBattute(attesa, griglia, cambio + 1)).toEqual({ battute: 0, battiti: 4, accesi: 4 })
  })

  it('un confine salvato un soffio prima della battuta conta come quella battuta', () => {
    const quasi = { sezione: 1, al_secondo: cambio - 0.002 }
    expect(contoBattute(quasi, griglia, campione(inizio(64) + 0.01))).toEqual({ battute: 2, battiti: 4, accesi: 1 })
  })

  it('usa i battiti del marcatore, non sempre 4', () => {
    const g3 = fissa(100, 0.5, 3)
    const b = (3 * 60) / 100
    const a = { sezione: 0, al_secondo: 0.5 + 10 * b }
    expect(contoBattute(a, g3, 0.5 + 8 * b + b * 0.7)).toEqual({ battute: 2, battiti: 3, accesi: 3 })
    expect(contoBattute(a, g3, 0.5 + 8 * b + 0.01)).toEqual({ battute: 2, battiti: 3, accesi: 1 })
  })

  it('prima della prima battuta conta le battute fino al cambio', () => {
    const a = { sezione: 0, al_secondo: inizio(2) }
    // 0 s cade nella battuta -2 (da -2,56 a 0,11 s), all'ultimo battito
    expect(contoBattute(a, griglia, 0)).toEqual({ battute: 4, battiti: 4, accesi: 4 })
  })

  it("senza griglia o senza confine non c'è conto", () => {
    expect(contoBattute(attesa, null, 100)).toBeNull()
    expect(contoBattute({ sezione: 1, al_secondo: null }, griglia, 100)).toBeNull()
    expect(contoBattute(null, griglia, 100)).toBeNull()
  })
})

describe('attesaDaMostrare', () => {
  const sezioni = [{ nome: 'INTRO' }, { nome: 'A' }, { nome: 'B' }]
  const passaggio = { brano: 'x', sezione: 1, caricato: true, titolo: 'Taverna', nome_sezione: 'Rissa' }

  it('mostra il salto nel brano che suona con il nome della sezione', () => {
    const stato = { in_attesa: { sezione: 2, al_secondo: 20 }, passaggio: null, sezioni }
    expect(attesaDaMostrare(stato)).toEqual({ attesa: { sezione: 2, al_secondo: 20 }, nome: 'B' })
  })

  it('mostra il passaggio a un altro brano con il suo confine, come un salto nel brano', () => {
    const stato = { in_attesa: null, passaggio: { ...passaggio, al_secondo: 31.5 }, sezioni }
    expect(attesaDaMostrare(stato)).toEqual({
      attesa: { sezione: 1, al_secondo: 31.5 },
      nome: 'Rissa di Taverna',
    })
  })

  it('non mostra nulla per un passaggio senza confine (subito, o dal brano senza griglia)', () => {
    expect(attesaDaMostrare({ in_attesa: null, passaggio: { ...passaggio, al_secondo: null }, sezioni })).toBeNull()
    expect(attesaDaMostrare({ in_attesa: null, passaggio: null, sezioni })).toBeNull()
  })
})

describe('quandoDalClic', () => {
  const clic = (shiftKey: boolean, metaKey = false, ctrlKey = false) => ({ shiftKey, metaKey, ctrlKey })

  it('clic alla fine della sezione, Maiusc al prossimo giro, Maiusc+Mod subito', () => {
    expect(quandoDalClic(clic(false))).toBe('fine')
    expect(quandoDalClic(clic(true))).toBe('giro')
    expect(quandoDalClic(clic(true, true))).toBe('subito')
    expect(quandoDalClic(clic(true, false, true))).toBe('subito')
  })

  it('Mod senza Maiusc resta un clic semplice', () => {
    expect(quandoDalClic(clic(false, true))).toBe('fine')
  })
})
