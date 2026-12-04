import { describe, expect, it } from 'vitest'
import { AUTORI_ICONE, ELENCO_ICONE } from '../assets/icone-suoni/elenco'
import { cercaIcone, COLORI_SUONO, contenutoGettone, iconaPerId, suggerisciIcone, urlIcona } from './icone-suoni'

const ids = (voci: { id: string }[]) => voci.map((v) => v.id)

describe('contenutoGettone', () => {
  const rain = urlIcona('heavy-rain')

  it("l'immagine vince sull'icona", () => {
    expect(contenutoGettone({ icona: 'heavy-rain', immagine: 'a.png' }, null)).toEqual({ immagine: 'a.png', icona: null })
  })

  it("un'immagine che non si carica lascia il posto all'icona", () => {
    expect(contenutoGettone({ icona: 'heavy-rain', immagine: 'a.png' }, 'a.png')).toEqual({ immagine: null, icona: rain })
  })

  it('un\'altra immagine, scelta dopo quella rotta, si prova di nuovo', () => {
    expect(contenutoGettone({ immagine: 'b.png' }, 'a.png')).toEqual({ immagine: 'b.png', icona: null })
  })

  it('immagine rotta e nessuna icona: niente gettone, e il riquadro non ne riserva il posto', () => {
    expect(contenutoGettone({ immagine: 'a.png' }, 'a.png')).toBeNull()
    expect(contenutoGettone({ icona: 'non-esiste' }, null)).toBeNull()
    expect(contenutoGettone({}, null)).toBeNull()
  })
})

describe('elenco delle icone', () => {
  it('ha tra 120 e 200 icone, ognuna con il suo file e senza doppioni', () => {
    expect(ELENCO_ICONE.length).toBeGreaterThanOrEqual(120)
    expect(ELENCO_ICONE.length).toBeLessThanOrEqual(200)
    expect(new Set(ids(ELENCO_ICONE)).size).toBe(ELENCO_ICONE.length)
    for (const v of ELENCO_ICONE) expect(urlIcona(v.id), v.id).toBeTruthy()
  })

  it('dà a ogni icona un autore citato, un nome e parole per la ricerca', () => {
    for (const v of ELENCO_ICONE) {
      expect(AUTORI_ICONE[v.autore], v.id).toBeDefined()
      expect(v.nome, v.id).not.toBe('')
      expect(v.parole.length, v.id).toBeGreaterThanOrEqual(2)
      expect(v.id).toMatch(/^[a-z0-9]+(-[a-z0-9]+)*$/)
    }
  })

  it('non trova un id che non è nel set', () => {
    expect(iconaPerId('cannon')?.nome).toBe('Cannone')
    expect(iconaPerId('non-esiste')).toBeUndefined()
    expect(urlIcona('non-esiste')).toBeUndefined()
  })
})

describe('cercaIcone', () => {
  it('trova per parola italiana, anche al plurale o senza accenti', () => {
    expect(ids(cercaIcone('cannone'))[0]).toBe('cannon')
    expect(ids(cercaIcone('bosco'))).toContain('forest')
    expect(ids(cercaIcone('lupi'))).toContain('wolf-howl')
    // la radice toglie solo la vocale finale: «nuvole» trova «nuvola» (l'esempio del commento in icone-suoni.ts)
    expect(ids(cercaIcone('nuvole'))).toContain('heavy-rain')
    expect(ids(cercaIcone('falo'))).toContain('campfire')
    expect(ids(cercaIcone('Falò'))).toContain('campfire')
  })

  it('con più parole tiene le icone che le hanno tutte', () => {
    const trovate = ids(cercaIcone('lupo notte'))
    expect(trovate).toContain('wolf-howl')
    expect(trovate).not.toContain('wolf-head')
  })

  it('mette prima chi ha la parola intera nel nome', () => {
    expect(ids(cercaIcone('pioggia'))[0]).toBe('heavy-rain')
  })

  it('senza testo risponde con tutto il set, nell’ordine dell’elenco', () => {
    expect(ids(cercaIcone('  '))).toEqual(ids(ELENCO_ICONE))
  })

  it('senza risultati risponde con una lista vuota', () => {
    expect(cercaIcone('zzzz')).toEqual([])
  })
})

describe('suggerisciIcone', () => {
  it('propone le icone che il nome del suono nomina', () => {
    expect(ids(suggerisciIcone('Cannonata in lontananza'))).toContain('cannon-shot')
    expect(ids(suggerisciIcone('Pioggia sulla finestra'))[0]).toBe('heavy-rain')
    expect(ids(suggerisciIcone('Lupi nel bosco'))).toEqual(expect.arrayContaining(['wolf-howl', 'forest']))
  })

  it('ignora le parole corte e quelle senza icona', () => {
    expect(suggerisciIcone('di la da')).toEqual([])
    expect(suggerisciIcone('Registrazione 0042')).toEqual([])
  })

  it('ne propone al massimo sei', () => {
    expect(suggerisciIcone('fuoco fiamma incendio pioggia vento neve lupo drago').length).toBeLessThanOrEqual(6)
  })
})

describe('tavolozza', () => {
  it('ha otto colori, le stesse chiavi del server', () => {
    expect(COLORI_SUONO.map((c) => c.chiave)).toEqual([
      'rosso',
      'arancio',
      'giallo',
      'verde',
      'azzurro',
      'blu',
      'viola',
      'rosa',
    ])
  })
})
