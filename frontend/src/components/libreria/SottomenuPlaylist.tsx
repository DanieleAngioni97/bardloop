import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import type { Playlist } from '../../api'
import { useLibreria } from '../../libreria-contesto'
import { voceDopoTasto, VOCI_MENU } from '../../lib/menu'
import { latoSottomenu, spostamentoSottomenu } from '../../lib/menu-suono'
import { gruppiPlaylist, leggiRecenti } from '../../lib/playlist-recenti'
import './SottomenuPlaylist.css'

type Props = {
  /** I brani da aggiungere: uno ora, più d'uno dalla selezione */
  ids: string[]
  /** La playlist in cui si guardano i brani: non è una scelta */
  esclusa?: string
  onCrea: () => void
  onScegli: (playlist: Playlist) => void
}

const Freccia = () => (
  <svg className="freccia" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
    <path d="m6 3.5 4.5 4.5L6 12.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)

/**
 * La voce «Aggiungi alla playlist» del menu di un brano, con il suo sottomenu laterale, come su Tidal:
 * «Crea una nuova playlist», poi quelle usate di recente e tutte le altre. Si apre al passaggio del mouse,
 * al clic e da tastiera con →; ← o Esc lo chiudono e riportano il fuoco sulla voce. Le playlist che hanno
 * già tutti i brani restano visibili ma spente. La tendina sotto (MenuAzioni) chiude tutto dopo una scelta.
 */
export function SottomenuPlaylist({ ids, esclusa, onCrea, onScegli }: Props) {
  const { playlist } = useLibreria()
  const radice = useRef<HTMLDivElement>(null)
  const [aperto, setAperto] = useState<{ daTastiera: boolean } | null>(null)

  // il mouse che passa su un'altra voce della tendina chiude il sottomenu
  const eAperto = aperto !== null
  useEffect(() => {
    const tendina = radice.current?.closest('[role="menu"]')
    if (!eAperto || !tendina) return
    const passa = (e: Event) => {
      if (!radice.current?.contains(e.target as Node)) setAperto(null)
    }
    tendina.addEventListener('mouseover', passa)
    return () => tendina.removeEventListener('mouseover', passa)
  }, [eAperto])

  return (
    <div ref={radice} className="voce-con-sotto">
      <button
        role="menuitem"
        className="con-dettaglio"
        aria-haspopup="menu"
        aria-expanded={eAperto}
        onMouseEnter={() => setAperto((a) => a ?? { daTastiera: false })}
        // il clic apre il sottomenu e lascia aperta la tendina (MenuAzioni la chiuderebbe dopo ogni voce);
        // un clic senza puntatore (Invio, Spazio) è da tastiera: il fuoco entra nel sottomenu
        onClick={(e) => {
          e.stopPropagation()
          setAperto({ daTastiera: e.detail === 0 })
        }}
        onKeyDown={(e) => {
          if (e.key !== 'ArrowRight') return
          e.preventDefault()
          e.stopPropagation()
          setAperto({ daTastiera: true })
        }}
      >
        <span>Aggiungi alla playlist</span>
        <span className="dettaglio">
          <Freccia />
        </span>
      </button>
      {aperto && (
        <Scelte
          ids={ids}
          esclusa={esclusa}
          tutte={playlist}
          daTastiera={aperto.daTastiera}
          onCrea={onCrea}
          onScegli={onScegli}
          onChiudi={() => {
            radice.current?.querySelector<HTMLElement>('[aria-haspopup]')?.focus()
            setAperto(null)
          }}
        />
      )}
    </div>
  )
}

function Scelte({
  ids,
  esclusa,
  tutte,
  daTastiera,
  onCrea,
  onScegli,
  onChiudi,
}: Props & { tutte: Playlist[]; daTastiera: boolean; onChiudi: () => void }) {
  const radice = useRef<HTMLDivElement>(null)
  const [posto, setPosto] = useState<{ lato: 'destra' | 'sinistra'; dy: number } | null>(null)
  const gruppi = gruppiPlaylist(tutte, leggiRecenti(), esclusa)

  // misura il sottomenu prima di mostrarlo: di lato alla voce, dentro la finestra
  useLayoutEffect(() => {
    const sotto = radice.current
    const riga = sotto?.parentElement?.getBoundingClientRect()
    if (!sotto || !riga) return
    const { width, height } = sotto.getBoundingClientRect()
    setPosto({
      lato: latoSottomenu({ destra: riga.right, sinistra: riga.left }, width, window.innerWidth),
      dy: spostamentoSottomenu(riga.top - 4, height, window.innerHeight),
    })
  }, [])

  const voci = () => Array.from(radice.current?.querySelectorAll<HTMLElement>(VOCI_MENU) ?? [])

  // da tastiera il fuoco va alla prima scelta, quando il sottomenu è misurato e visibile (prima non lo prende)
  const misurato = posto !== null
  useEffect(() => {
    if (daTastiera && misurato) voci()[0]?.focus()
  }, [daTastiera, misurato])

  const naviga = (e: KeyboardEvent) => {
    if (e.key === 'ArrowLeft' || e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      onChiudi()
      return
    }
    // le scelte spente restano raggiungibili: se ne legge il motivo
    const scelte = voci()
    const prossima = voceDopoTasto(e.key, scelte.indexOf(document.activeElement as HTMLElement), scelte.map(() => true))
    if (prossima === null) return
    // le frecce su e giù, Home e Fine muovono il fuoco qui, non nella tendina che sta sotto
    e.preventDefault()
    e.stopPropagation()
    scelte[prossima].focus()
  }

  const scelta = (p: Playlist) => {
    const giaPresente = ids.every((id) => p.brani.includes(id))
    return (
      <button
        key={p.id}
        role="menuitem"
        className={giaPresente ? 'con-dettaglio' : undefined}
        aria-disabled={giaPresente ? true : undefined}
        onClick={() => onScegli(p)}
      >
        <span className="nome-playlist">{p.nome}</span>
        {giaPresente && <span className="dettaglio">Già presente</span>}
      </button>
    )
  }
  const gruppo = (nome: string, elenco: Playlist[]) =>
    elenco.length > 0 && (
      <div role="group" aria-label={nome}>
        <p className="menu-gruppo" aria-hidden="true">
          {nome}
        </p>
        {elenco.map(scelta)}
      </div>
    )

  return (
    <div
      ref={radice}
      className={`menu menu-sotto a-${posto?.lato ?? 'destra'}`}
      role="menu"
      aria-label="Aggiungi alla playlist"
      style={{ visibility: posto ? undefined : 'hidden', transform: posto?.dy ? `translateY(${posto.dy}px)` : undefined }}
      onKeyDown={naviga}
    >
      <button role="menuitem" onClick={onCrea}>
        <span className="segno-piu" aria-hidden="true">
          +
        </span>
        Crea una nuova playlist
      </button>
      {gruppi.recenti.length + gruppi.altre.length > 0 && <hr />}
      {gruppo('Usate di recente', gruppi.recenti)}
      {gruppo('Tutte le playlist', gruppi.altre)}
    </div>
  )
}
