import { readFileSync } from 'node:fs'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { Brano } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { ElencoBrani } from './ElencoBrani'

// le preferenze toccano `localStorage` al caricamento, che in Node 24 (quello della CI) non c'è: qui non servono
vi.mock('../../lib/preferenze', () => ({ preferenze: { leggi: () => null, scrivi: () => {} } }))

const brano = (id: string, titolo: string, sezioni: string[]): Brano => ({
  id,
  percorso: `${id}.mp3`,
  titolo,
  artista: 'Artista',
  album: 'Album',
  durata_s: 200,
  ha_scheda: sezioni.length > 0,
  sezioni,
  preferito: false,
  album_id: 'album',
})

const COMANDI: Comandi = {
  azione: () => {},
  vai: () => {},
  apriScheda: () => {},
  avviso: () => {},
  branoCorrente: null,
  suona: false,
  ascolto: { brano: null, sezione: null, inAttesa: null, passaggio: null },
}

const LIBRERIA = { playlist: [], preferiti: [], alternaPreferito: async () => {} } as unknown as Libreria

const html = (brani: Brano[], comandi: Comandi = COMANDI) =>
  renderToStaticMarkup(
    <ComandiContesto.Provider value={comandi}>
      <Contesto.Provider value={LIBRERIA}>
        <ElencoBrani brani={brani} conAlbum />
      </Contesto.Provider>
    </ComandiContesto.Provider>,
  )

const nomi = (n: number) => Array.from({ length: n }, (_, i) => `Sezione numero ${i + 1}`)

const indice = readFileSync(new URL('../../index.css', import.meta.url), 'utf8')

/** Il corpo della prima regola CSS che ha esattamente questo selettore. */
function regola(selettore: string): string {
  const riga = selettore.replace(/[.[\]()>]/g, '\\$&').replace(/ /g, '\\s+')
  const trovata = new RegExp(`(?:^|\\}|\\*/)\\s*${riga}\\s*\\{([^}]*)\\}`, 'm').exec(indice)
  if (!trovata) throw new Error(`regola assente: ${selettore}`)
  return trovata[1]
}

describe('sezioni nella lista dei brani', () => {
  it('con 15 sezioni stanno tutte, per nome intero, in un solo gruppo dentro la cella del titolo', () => {
    const pagina = html([brano('a', 'Titolo', nomi(15))])
    const cella = /<span role="cell" class="titolo-cella">(.*?)<\/span><span role="cell"><button/s.exec(pagina)
    expect(cella).not.toBeNull()
    const gruppo = /<span class="anteprima-sezioni" role="group"[^>]*>(.*)<\/span>$/s.exec(cella![1])
    expect(gruppo).not.toBeNull()
    expect(gruppo![1].match(/<button /g)).toHaveLength(15)
    for (const nome of nomi(15)) expect(gruppo![1]).toContain(`>${nome}</button>`)
    expect(pagina.match(/class="anteprima-sezioni"/g)).toHaveLength(1)
  })

  it('un brano senza scheda non ha il gruppo delle sezioni', () => {
    expect(html([brano('a', 'Titolo', [])])).not.toContain('anteprima-sezioni')
  })

  it('la sezione che suona e quella in attesa restano evidenziate, anche con 15 sezioni', () => {
    const ascolto = { brano: 'a', sezione: 3, inAttesa: 11, passaggio: null }
    const pagina = html([brano('a', 'Titolo', nomi(15))], { ...COMANDI, ascolto })
    expect(pagina.match(/class="box corrente"/g)).toHaveLength(1)
    expect(pagina.match(/class="box in-attesa"/g)).toHaveLength(1)
    expect(pagina).toMatch(/class="box corrente"[^>]*>Sezione numero 4</)
    expect(pagina).toMatch(/class="box in-attesa"[^>]*>Sezione numero 12</)
  })

  it('i box vanno a capo nella colonna e hanno la larghezza del loro nome, entro un massimo', () => {
    const gruppo = regola('.anteprima-sezioni')
    expect(gruppo).toMatch(/display:\s*flex/)
    expect(gruppo).toMatch(/flex-wrap:\s*wrap/)
    const box = regola('.anteprima-sezioni .box')
    // larghezza dal testo, non uguale per tutti e non fissa
    expect(box).toMatch(/flex:\s*0 0 auto/)
    expect(box).not.toMatch(/(?<!-)width:\s*\d/)
    // un tasto abbastanza largo da colpire e un tetto perché un nome lungo non invada la riga
    expect(box).toMatch(/min-width:\s*3\.25rem/)
    expect(box).toMatch(/max-width:\s*\d/)
  })
})
