import { describe, expect, it } from 'vitest'
import { fraseAiuto, ZONE_AIUTO } from './aiuto'

describe('riga di aiuto dell\'editor', () => {
  it('ha una frase per ogni zona dell\'onda e della lista', () => {
    for (const zona of ZONE_AIUTO) expect(fraseAiuto(zona).length).toBeGreaterThan(10)
  })

  it('su un segnaposto spiega come spostarlo, ascoltarlo, rinominarlo ed eliminarlo', () => {
    const frase = fraseAiuto('segnaposto')
    expect(frase).toMatch(/[Tt]rascina/)
    expect(frase).toMatch(/doppio clic: suona/)
    expect(frase).toMatch(/Invio o tasto destro: rinomina/)
    expect(frase).not.toMatch(/doppio clic sul nome/)
    expect(frase).toMatch(/Canc/)
  })

  it('sulla striscia delle battute spiega come scegliere, togliere e spostare un marcatore', () => {
    const frase = fraseAiuto('striscia-battute')
    expect(frase).toMatch(/clic su un rombo/i)
    expect(frase).toMatch(/Canc/)
    expect(frase).toMatch(/Alt\+clic/)
    expect(frase).toMatch(/doppio clic/)
  })

  it("sull'onda spiega che il doppio clic suona da lì in adaptive, e dov'è Play", () => {
    const frase = fraseAiuto('onda')
    expect(frase).toMatch(/doppio clic: suona da lì in adaptive/)
    expect(frase).toMatch(/Spazio/)
  })

  it("sull'onda e sul tratto spiega Maiuscolo+clic e la sezione da analizzare", () => {
    expect(fraseAiuto('onda')).toMatch(/Maiuscolo\+clic/)
    expect(fraseAiuto('tratto')).toMatch(/inizio e fine/i)
    expect(fraseAiuto('lista')).toMatch(/Analizza la sezione/)
  })

  it('sulla griglia spiega Azzera griglia', () => {
    expect(fraseAiuto('griglia')).toMatch(/Azzera griglia/)
  })

  it('fuori da ogni zona ricorda le scorciatoie, coi tasti del sistema in uso', () => {
    expect(fraseAiuto(null, 'mac')).toMatch(/^Cmd\+Z annulla · Cmd\+S salva · \? mostra tutte le scorciatoie/)
    expect(fraseAiuto(null, 'altro')).toMatch(/^Ctrl\+Z annulla · Ctrl\+S salva · \? mostra tutte le scorciatoie/)
  })

  it('fuori da ogni zona ricorda anche la ricerca nella libreria, coi tasti del sistema', () => {
    expect(fraseAiuto(null, 'mac')).toMatch(/Cmd\+F cerca nella libreria/)
    expect(fraseAiuto(null, 'altro')).toMatch(/Ctrl\+F cerca nella libreria/)
  })

  it('fuori da ogni zona dice anche dove sta la guida al tempo', () => {
    expect(fraseAiuto(null, 'mac')).toMatch(/guida al tempo/i)
  })

  it('sul pulsante della guida dice cosa c\'è dentro', () => {
    expect(fraseAiuto('guida-tempo')).toMatch(/ricette/i)
    expect(fraseAiuto('guida-tempo')).toMatch(/rampa/i)
  })

  it('sul registro cita annulla e ripeti dell\'elenco unico', () => {
    expect(fraseAiuto('registro', 'mac')).toMatch(/Cmd\+Z e Cmd\+Maiusc\+Z/)
    expect(fraseAiuto('registro', 'altro')).toMatch(/Ctrl\+Z e Ctrl\+Maiusc\+Z/)
  })

  it('Alt si legge Option su Mac, in ogni frase che lo cita', () => {
    for (const zona of ZONE_AIUTO) {
      expect(fraseAiuto(zona, 'mac')).not.toMatch(/\bAlt\b/)
      expect(fraseAiuto(zona, 'altro')).not.toContain('Option')
    }
    expect(fraseAiuto('striscia-battute', 'mac')).toMatch(/Option: solo lei.*Option\+clic/)
    expect(fraseAiuto('striscia-battute', 'altro')).toMatch(/Alt: solo lei.*Alt\+clic/)
    expect(fraseAiuto('lista', 'mac')).toContain('Option+frecce su/giù')
    expect(fraseAiuto('lista', 'altro')).toContain('Alt+frecce su/giù')
  })
})
