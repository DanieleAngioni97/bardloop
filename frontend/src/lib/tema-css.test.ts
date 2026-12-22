/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

// I temi cambiano i token di :root: un colore scritto a mano fuori dai token resterebbe quello
// del tema base in ogni altro tema.
const css = readFileSync(new URL('../index.css', import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')
const onda = readFileSync(new URL('../components/Onda.tsx', import.meta.url), 'utf8')

const radice = css.slice(css.indexOf(':root'), css.indexOf('}', css.indexOf(':root')))

/** Il testo del CSS senza i blocchi che definiscono i token (ogni `:root { … }` o `:where(:root) { … }`). */
function fuoriDaiToken(): string {
  return css.replace(/(?::where\(:root\)|:root)\s*\{[^}]*\}/g, '')
}

describe('colori del CSS', () => {
  // un tema chiaro non può trovarsi ombre o veli scuri scritti a mano: tutto passa dai token
  it('stanno nei token: fuori da :root nessun colore scritto a mano', () => {
    // anche nei data-URI degli SVG, dove il # si scrive %23
    const colori = fuoriDaiToken().match(/(?:#|%23)[0-9a-fA-F]{3,8}\b|(?:rgba?|hsla?)\([^)]*\)/g) ?? []
    expect(colori).toEqual([])
  })

  it('le ombre hanno colore e forza nei token (--ombra, --ombra-forza): un tema chiaro le alleggerisce', () => {
    expect(radice).toMatch(/--ombra:/)
    expect(radice).toMatch(/--ombra-forza:\s*1\s*;/)
    const ombre = fuoriDaiToken().match(/box-shadow:[^;]*;/g) ?? []
    expect(ombre.length).toBeGreaterThan(3)
    for (const ombra of ombre) {
      if (ombra.includes('var(--ombra)')) expect(ombra).toContain('var(--ombra-forza)')
    }
  })

  it('il logo che scorre usa i token, non esadecimali', () => {
    expect(onda).not.toMatch(/#[0-9a-fA-F]{6}/)
  })
})

describe('alias semantici', () => {
  it('primario e secondario seguono ciano e ambra', () => {
    expect(radice).toMatch(/--primario:\s*var\(--ciano\)/)
    expect(radice).toMatch(/--secondario:\s*var\(--ambra\)/)
  })

  it('i token di base non cambiano nome', () => {
    for (const nome of ['--notte', '--asfalto', '--asfalto-alto', '--linea', '--linea-forte', '--onda', '--testo']) {
      expect(radice).toContain(`${nome}:`)
    }
  })
})

describe('movimento ridotto', () => {
  it('una regola generale ferma animazioni e transizioni se il sistema chiede meno movimento', () => {
    const blocco = css.match(/@media \(prefers-reduced-motion: reduce\) \{\s*\*,[^{]*\{([^}]*)\}/)
    expect(blocco?.[1]).toMatch(/animation-duration:\s*0\.01ms\s*!important/)
    expect(blocco?.[1]).toMatch(/transition-duration:\s*0\.01ms\s*!important/)
  })
})
