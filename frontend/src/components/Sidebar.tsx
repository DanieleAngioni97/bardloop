import { useState } from 'react'
import { useComandi } from '../comandi'
import { useLibreria } from '../libreria-contesto'
import { conteggio } from '../lib/libreria'
import type { Pagina } from '../lib/navigazione'
import { useAzioniPlaylist } from './libreria/azioniPlaylist'
import { CampoNome } from './libreria/CampoNome'
import { Copertina, Mosaico } from './libreria/Copertina'
import { MenuAzioni, type Apertura } from './MenuAzioni'

type Voce = { pagina: Pagina; nome: string }

const LIBRERIA: Voce[] = [
  { pagina: { tipo: 'album' }, nome: 'Album' },
  { pagina: { tipo: 'artisti' }, nome: 'Artisti' },
  { pagina: { tipo: 'brani' }, nome: 'Brani' },
  { pagina: { tipo: 'soundboard-tutte' }, nome: 'Soundboard' },
]

const IN_FONDO: Voce[] = [
  { pagina: { tipo: 'coda' }, nome: 'Coda' },
  { pagina: { tipo: 'impostazioni' }, nome: 'Impostazioni' },
]

type Props = { pagina: Pagina | null; inCoda: number; collegato: boolean; esci: (() => void) | null }

// dentro una soundboard resta evidenziata la voce Soundboard, come un album sotto Album;
// Impostazioni resta evidenziata anche sul gruppo di scorciatoie aperto dall'editor
const stessa = (a: Pagina | null, b: Pagina) =>
  JSON.stringify(a) === JSON.stringify(b) ||
  (a?.tipo === 'soundboard' && b.tipo === 'soundboard-tutte') ||
  (a?.tipo === 'impostazioni' && b.tipo === 'impostazioni')

export function Sidebar({ pagina, inCoda, collegato, esci }: Props) {
  const { vai, avviso } = useComandi()
  const libreria = useLibreria()
  const { rinomina, elimina } = useAzioniPlaylist()
  const [menu, setMenu] = useState<{ id: string; apertura: Apertura } | null>(null)
  const [inModifica, setInModifica] = useState<string | null>(null)

  const voce = (v: Voce, extra?: React.ReactNode) => (
    <li key={v.nome}>
      <button
        className={stessa(pagina, v.pagina) ? 'voce attiva' : 'voce'}
        aria-current={stessa(pagina, v.pagina) ? 'page' : undefined}
        onClick={() => vai(v.pagina)}
      >
        {v.nome}
        {extra}
      </button>
    </li>
  )

  const nuova = async () => {
    try {
      const p = await libreria.creaPlaylist(`Playlist ${libreria.playlist.length + 1}`)
      vai({ tipo: 'playlist', id: p.id })
    } catch (e) {
      avviso((e as Error).message)
    }
  }

  return (
    <nav className="sidebar" aria-label="Sezioni dell'app">
      <ul>{LIBRERIA.map((v) => voce(v))}</ul>

      <div className="raccolte">
        <div className="raccolte-testa">
          <h2>Le tue playlist</h2>
          <button className="icona" onClick={nuova} aria-label="Nuova playlist" title="Nuova playlist">
            +
          </button>
        </div>
        <ul>
          <li>
            <button
              className={`raccolta ${pagina?.tipo === 'preferiti' ? 'attiva' : ''}`}
              onClick={() => vai({ tipo: 'preferiti' })}
            >
              <span className="copertina mini preferiti" aria-hidden="true">
                ♥
              </span>
              <span>
                <span className="nome">Brani preferiti</span>
                <span className="sotto">{conteggio(libreria.preferiti.length)}</span>
              </span>
            </button>
          </li>
          {libreria.playlist.map((p) => {
            const ids = p.brani.filter((id) => libreria.perId.has(id))
            const album = [...new Set(ids.map((id) => libreria.perId.get(id)?.album_id))]
            const copertine = album.flatMap((a) => ids.find((id) => libreria.perId.get(id)?.album_id === a) ?? [])
            const attiva = pagina?.tipo === 'playlist' && pagina.id === p.id
            const copertina = copertine.length ? (
              <Mosaico ids={copertine} titolo={p.nome} className="mini" />
            ) : (
              <Copertina id={null} titolo={p.nome} className="mini" />
            )
            if (inModifica === p.id) {
              return (
                <li key={p.id} className="con-menu">
                  <div className="raccolta">
                    {copertina}
                    <CampoNome
                      iniziale={p.nome}
                      className="nome-in-modifica"
                      onFine={(nome) => {
                        setInModifica(null)
                        if (nome !== null) rinomina(p, nome)
                      }}
                    />
                  </div>
                </li>
              )
            }
            return (
              <li
                key={p.id}
                className="con-menu"
                data-playlist-id={p.id}
                onContextMenu={(e) => {
                  e.preventDefault()
                  setMenu({ id: p.id, apertura: { x: e.clientX, y: e.clientY } })
                }}
              >
                <button className={`raccolta ${attiva ? 'attiva' : ''}`} onClick={() => vai({ tipo: 'playlist', id: p.id })}>
                  {copertina}
                  <span>
                    <span className="nome">{p.nome}</span>
                    <span className="sotto">{conteggio(p.brani.length)}</span>
                  </span>
                </button>
                <MenuAzioni
                  etichetta={`Altre azioni per ${p.nome}`}
                  apertura={menu?.id === p.id ? menu.apertura : null}
                  onApertura={(apertura) => setMenu(apertura ? { id: p.id, apertura } : null)}
                >
                  <button role="menuitem" onClick={() => setInModifica(p.id)}>
                    Rinomina
                  </button>
                  <button
                    role="menuitem"
                    onClick={async () => {
                      if ((await elimina(p)) && attiva) vai({ tipo: 'album' })
                    }}
                  >
                    Elimina
                  </button>
                </MenuAzioni>
              </li>
            )
          })}
        </ul>
      </div>

      <ul className="in-fondo">
        {IN_FONDO.map((v) => voce(v, v.pagina.tipo === 'coda' && inCoda > 0 ? <span className="conta">{inCoda}</span> : null))}
        {esci && (
          <li>
            <button className="voce" onClick={esci} title="Chiude Bardloop e il motore audio">
              Esci
            </button>
          </li>
        )}
      </ul>
      {!collegato && <p className="scollegato">Server non raggiungibile: riprovo…</p>}
    </nav>
  )
}
