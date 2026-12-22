/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import {
  alCambioTema,
  annunciaTema,
  anteprimaDaCss,
  FAMIGLIE,
  idTemaValido,
  scelteIniziali,
  scriviTema,
  statoTema,
  TEMI,
  temiDisponibiliPerFamiglia,
  versioneTema,
} from './temi'

const PERSONALI = { fondo: '#12131f', primario: '#4fe3d6', secondario: '#f2b33d' }
const TUTTI = new Set(TEMI.map((t) => t.id))
const ID_ATTESI = [
  'base',
  'ottone',
  'roccia',
  'taverna',
  'neon',
  'cianotipo',
  'brevetto',
  'pergamena',
  'lava',
  'bosco',
  'militech',
  'afterlife',
  'manuale',
  'frontiera',
  'personale',
]

describe('registro dei temi', () => {
  it('ha i temi del contratto, con il nome italiano', () => {
    expect(TEMI.map((t) => t.id).sort()).toEqual([...ID_ATTESI].sort())
    expect(TEMI.find((t) => t.id === 'ottone')?.nome).toBe('Ottone')
    expect(TEMI.find((t) => t.id === 'base')?.nome).toBe('Base')
    expect(TEMI.find((t) => t.id === 'personale')?.nome).toBe('Personale')
  })

  it('ogni tema ha descrizione, famiglia e tre colori di anteprima esadecimali', () => {
    for (const t of TEMI) {
      expect(t.descrizione.length, t.id).toBeGreaterThan(10)
      expect(FAMIGLIE, t.id).toContain(t.famiglia)
      expect(t.anteprima, t.id).toHaveLength(3)
      for (const colore of t.anteprima) expect(colore).toMatch(/^#[0-9a-f]{6}$/)
    }
  })

  it('i temi chiari sono Brevetto, Pergamena e Manuale', () => {
    expect(TEMI.filter((t) => t.chiaro).map((t) => t.id)).toEqual(['brevetto', 'pergamena', 'manuale'])
  })

  it('gli id coincidono con quelli accettati dal server (src/lettore/domain/defaults.py)', () => {
    const python = readFileSync(new URL('../../../src/lettore/domain/defaults.py', import.meta.url), 'utf8')
    const elenco = /THEMES = \(([^)]*)\)/.exec(python)![1]
    const delServer = [...elenco.matchAll(/"([a-z]+)"/g)].map((m) => m[1])
    expect(TEMI.map((t) => t.id).sort()).toEqual(delServer.sort())
  })
})

describe('idTemaValido', () => {
  it('un id sconosciuto o non testuale vale base', () => {
    expect(idTemaValido('ottone')).toBe('ottone')
    expect(idTemaValido('inesistente')).toBe('base')
    expect(idTemaValido(undefined)).toBe('base')
    expect(idTemaValido(42)).toBe('base')
  })
})

describe('temiDisponibiliPerFamiglia', () => {
  it('raggruppa per famiglia, nell’ordine Essenziale, Steampunk, Fantasy, Cyberpunk, Altre ambientazioni', () => {
    const gruppi = temiDisponibiliPerFamiglia(TUTTI)
    expect(gruppi.map((g) => g.famiglia)).toEqual([
      'Essenziale',
      'Steampunk',
      'Fantasy',
      'Cyberpunk',
      'Altre ambientazioni',
    ])
    const ids = (f: string) => gruppi.find((g) => g.famiglia === f)?.temi.map((t) => t.id)
    expect(ids('Essenziale')).toEqual(['base', 'personale'])
    expect(ids('Steampunk')).toEqual(['ottone', 'cianotipo', 'brevetto'])
    expect(ids('Fantasy')).toEqual(['taverna', 'pergamena', 'bosco', 'lava'])
    expect(ids('Cyberpunk')).toEqual(['neon', 'militech', 'afterlife', 'manuale'])
    expect(ids('Altre ambientazioni')).toEqual(['roccia', 'frontiera'])
  })

  it('un tema senza file CSS non compare; Base e Personale ci sono sempre', () => {
    const gruppi = temiDisponibiliPerFamiglia(new Set(['ottone']))
    expect(gruppi.flatMap((g) => g.temi.map((t) => t.id))).toEqual(['base', 'personale', 'ottone'])
  })

  it('una famiglia senza temi disponibili non compare', () => {
    const gruppi = temiDisponibiliPerFamiglia(new Set())
    expect(gruppi.map((g) => g.famiglia)).toEqual(['Essenziale'])
  })
})

describe('statoTema', () => {
  it('un tema con il suo file si applica così com’è', () => {
    const stato = statoTema({ tema: 'ottone', decorazioni: true, colori_personali: PERSONALI }, TUTTI)
    expect(stato).toMatchObject({ tema: 'ottone', decorazioni: true, css: '' })
  })

  it('un tema il cui file non c’è (ancora) ricade su base', () => {
    const stato = statoTema({ tema: 'ottone', decorazioni: true, colori_personali: PERSONALI }, new Set())
    expect(stato.tema).toBe('base')
  })

  it('un id sconosciuto ricade su base', () => {
    expect(statoTema({ tema: 'xyz', decorazioni: true, colori_personali: PERSONALI }, TUTTI).tema).toBe('base')
  })

  it('il tema personale porta il suo CSS, ricavato dai tre colori, con color-scheme', () => {
    const stato = statoTema({ tema: 'personale', decorazioni: true, colori_personali: PERSONALI }, TUTTI)
    expect(stato.tema).toBe('personale')
    expect(stato.css).toContain('[data-tema="personale"]')
    expect(stato.css).toContain('color-scheme: dark;')
    expect(stato.css).toContain('--notte: #12131f;')
  })

  it('un fondo chiaro dichiara color-scheme: light', () => {
    const colori = { ...PERSONALI, fondo: '#f6f0e2' }
    expect(statoTema({ tema: 'personale', decorazioni: true, colori_personali: colori }, TUTTI).css).toContain(
      'color-scheme: light;',
    )
  })

  it('le decorazioni spente passano così come sono', () => {
    expect(statoTema({ tema: 'ottone', decorazioni: false, colori_personali: PERSONALI }, TUTTI).decorazioni).toBe(false)
  })

  it('porta con sé gli avvisi sulle tinte vicine, solo per il personale', () => {
    const vicini = { ...PERSONALI, secondario: '#3fd08c' }
    expect(statoTema({ tema: 'personale', decorazioni: true, colori_personali: vicini }, TUTTI).avvisi).toHaveLength(1)
    expect(statoTema({ tema: 'ottone', decorazioni: true, colori_personali: vicini }, TUTTI).avvisi).toEqual([])
  })
})

describe('anteprimaDaCss', () => {
  const css = `
@import '@fontsource/marcellus-sc';
[data-tema="altro"] { --notte: #000001; --ciano: #000002; --ambra: #000003; }
:root[data-tema='roccia'] {
  color-scheme: dark;
  --notte: #101416;
  --asfalto: #1a1f22;
  --ciano: #4ee8c4;
  --ambra: #D9A75E;
}
[data-tema="roccia"] body { background: red; }
`

  it('legge fondo, primario e secondario dal blocco del tema', () => {
    expect(anteprimaDaCss(css, 'roccia')).toEqual(['#101416', '#4ee8c4', '#d9a75e'])
  })

  it('senza un token esadecimale restituisce null (resta quella del registro)', () => {
    expect(anteprimaDaCss(css, 'ottone')).toBeNull()
    expect(anteprimaDaCss('[data-tema="x"] { --notte: #111111; }', 'x')).toBeNull()
    expect(anteprimaDaCss('[data-tema="x"] { --notte: oklch(0.2 0 0); --ciano: #111111; --ambra: #222222 }', 'x')).toBeNull()
  })
})

/** Un elemento che ricorda ogni scrittura: serve a vedere se il tema viene tolto e rimesso. */
function elementoFinto(attributi: Record<string, string> = {}) {
  const valori = new Map(Object.entries(attributi))
  const scritture: string[] = []
  return {
    scritture,
    getAttribute: (nome: string) => valori.get(nome) ?? null,
    setAttribute(nome: string, valore: string) {
      scritture.push(`set ${nome}=${valore}`)
      valori.set(nome, valore)
    },
    removeAttribute(nome: string) {
      scritture.push(`remove ${nome}`)
      valori.delete(nome)
    },
  }
}

describe('scelteIniziali', () => {
  it('legge dal documento ciò che il server ci ha scritto', () => {
    const radice = elementoFinto({ 'data-tema': 'neon', 'data-decorazioni': 'no' })
    expect(scelteIniziali(radice)).toMatchObject({ tema: 'neon', decorazioni: false })
  })

  it('le decorazioni sono accese se il server non le spegne', () => {
    expect(scelteIniziali(elementoFinto({ 'data-tema': 'neon' }))?.decorazioni).toBe(true)
  })

  it('senza data-tema (pagina non servita dal server) non c’è niente da leggere', () => {
    expect(scelteIniziali(elementoFinto())).toBeNull()
  })

  it('i tre colori del tema personale arrivano da data-colori-personali', () => {
    const radice = elementoFinto({ 'data-tema': 'personale', 'data-colori-personali': '#102030,#aabbcc,#ddeeff' })
    expect(scelteIniziali(radice)?.colori_personali).toEqual({
      fondo: '#102030',
      primario: '#aabbcc',
      secondario: '#ddeeff',
    })
  })

  it('colori mancanti o malformati valgono quelli di fabbrica', () => {
    const di = (colori: string) =>
      scelteIniziali(elementoFinto({ 'data-tema': 'personale', 'data-colori-personali': colori }))
    const fabbrica = { fondo: '#12131f', primario: '#4fe3d6', secondario: '#f2b33d' }
    expect(di('rosso,verde,blu')?.colori_personali).toEqual(fabbrica)
    expect(di('#102030,#aabbcc')?.colori_personali).toEqual(fabbrica)
    expect(scelteIniziali(elementoFinto({ 'data-tema': 'personale' }))?.colori_personali).toEqual(fabbrica)
  })
})

describe('scriviTema', () => {
  const stile = () => ({ textContent: '' as string | null })
  const stato = (tema: string, decorazioni = true, css = '') => ({ tema, decorazioni, css })

  it('scrive tema e decorazioni sul documento', () => {
    const radice = elementoFinto()
    scriviTema(radice, stile(), stato('neon', false))
    expect(radice.getAttribute('data-tema')).toBe('neon')
    expect(radice.getAttribute('data-decorazioni')).toBe('no')
  })

  it('con le decorazioni accese toglie data-decorazioni', () => {
    const radice = elementoFinto({ 'data-tema': 'neon', 'data-decorazioni': 'no' })
    scriviTema(radice, stile(), stato('neon', true))
    expect(radice.getAttribute('data-decorazioni')).toBeNull()
  })

  it('lo stesso tema già sul documento non viene toccato: niente tolto e rimesso, niente lampo', () => {
    const radice = elementoFinto({ 'data-tema': 'neon', 'data-decorazioni': 'no' })
    scriviTema(radice, stile(), stato('neon', false))
    expect(radice.scritture).toEqual([])
  })

  it('lo stesso CSS del tema personale non si riscrive', () => {
    const radice = elementoFinto({ 'data-tema': 'personale' })
    const scritture: string[] = []
    let testo: string | null = '[data-tema="personale"] { --notte: #123456; }'
    const foglio = {
      get textContent() {
        return testo
      },
      set textContent(valore: string | null) {
        scritture.push(String(valore))
        testo = valore
      },
    }
    scriviTema(radice, foglio, stato('personale', true, testo!))
    expect(scritture).toEqual([])
    scriviTema(radice, foglio, stato('personale', true, '[data-tema="personale"] { --notte: #654321; }'))
    expect(scritture).toHaveLength(1)
  })

  it('finita la scrittura, toglie l’attesa del tema personale', () => {
    const radice = elementoFinto({ 'data-tema': 'personale', 'data-tema-in-attesa': '' })
    scriviTema(radice, stile(), stato('personale'))
    expect(radice.getAttribute('data-tema-in-attesa')).toBeNull()
  })

  it('un tema diverso da quello del server sì, si cambia', () => {
    const radice = elementoFinto({ 'data-tema': 'lava' })
    scriviTema(radice, stile(), stato('base'))
    expect(radice.getAttribute('data-tema')).toBe('base')
  })
})

describe('cambio di tema', () => {
  it('chi ascolta è avvisato a ogni tema applicato, e la versione sale', () => {
    const avviso = vi.fn()
    const smetti = alCambioTema(avviso)
    const prima = versioneTema()

    annunciaTema()
    annunciaTema()

    expect(avviso).toHaveBeenCalledTimes(2)
    expect(versioneTema()).toBe(prima + 2)
    smetti()
  })

  it('dopo aver smesso di ascoltare non arriva più nulla', () => {
    const avviso = vi.fn()
    alCambioTema(avviso)()

    annunciaTema()

    expect(avviso).not.toHaveBeenCalled()
  })
})
