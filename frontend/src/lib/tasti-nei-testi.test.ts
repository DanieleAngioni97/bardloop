import { describe, expect, it } from 'vitest'

/** I componenti, come testo: un tasto scritto a mano in un tooltip diverge dall'elenco unico (scorciatoie.ts)
 * appena si cambia una scorciatoia, e non dice Cmd o Option a seconda del sistema. */
const sorgenti = import.meta.glob('../**/*.tsx', { query: '?raw', import: 'default', eager: true }) as Record<string, string>

const componenti = Object.entries(sorgenti).filter(([file]) => !/\.test\.tsx$/.test(file))

const COMMENTO = /^\s*(\/\/|\/\*|\*|\{\/\*)/

/** Tasti o modificatori scritti per esteso in una riga di codice; vuoto se non ce ne sono. */
function tastiScrittiAMano(riga: string): string[] {
  if (COMMENTO.test(riga)) return []
  const trovati = [...riga.matchAll(/\b(Cmd|Ctrl|Option)\b/g)].map((m) => m[0])
  trovati.push(...[...riga.matchAll(/\((?:spazio|Spazio|Esc|Canc|Invio|Alt|Maiusc\w*|[A-Z?])\)/g)].map((m) => m[0]))
  // nei tooltip anche Canc e Alt nudi: «Anche Canc, Alt+clic…»
  if (/title/.test(riga)) trovati.push(...[...riga.matchAll(/\b(Canc|Alt|Spazio)\b/g)].map((m) => m[0]))
  return trovati
}

describe('tasti nei testi dei componenti', () => {
  it('trova i tasti scritti a mano', () => {
    expect(tastiScrittiAMano('title="Salva la scheda (Cmd/Ctrl+S)"')).toContain('Cmd')
    expect(tastiScrittiAMano("title={suona ? 'Pausa (spazio)' : 'Play (spazio)'}")).toContain('(spazio)')
    expect(tastiScrittiAMano('title="Brano successivo (N)"')).toEqual(['(N)'])
    expect(tastiScrittiAMano('title="Anche Canc, Alt+clic o doppio clic sul rombo"')).toEqual(['Canc', 'Alt'])
    expect(tastiScrittiAMano('title={titoloConTasto(\'Salva la scheda\', \'salva\', sistema)}')).toEqual([])
    expect(tastiScrittiAMano('  // Cmd+S salva')).toEqual([])
    expect(tastiScrittiAMano('<kbd>Esc</kbd>')).toEqual([])
  })

  it('nessun componente scrive un tasto a mano: viene dall\'elenco unico', () => {
    const trovati = componenti.flatMap(([file, testo]) =>
      testo.split('\n').flatMap((riga, i) => tastiScrittiAMano(riga).map((t) => `${file}:${i + 1} ${t}`)),
    )
    expect(trovati).toEqual([])
  })

  it('guarda davvero i componenti', () => {
    expect(componenti.length).toBeGreaterThan(20)
  })
})
