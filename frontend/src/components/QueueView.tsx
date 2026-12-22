import { useRef, useState } from 'react'
import { useComandi } from '../comandi'
import { useLibreria } from '../libreria-contesto'
import { sezioniCoda, vociFisse, type VoceDellaCoda } from '../lib/coda'
import type { StatoLento } from '../lib/player-store'
import { formatMinutiSecondi } from '../lib/tempo'
import { MenuAzioni, type Apertura } from './MenuAzioni'
import { aggiungiAPlaylist } from './libreria/azioniPlaylist'
import { useRiordinoRighe } from './libreria/useRiordinoRighe'

type Riordino = { su: boolean; giu: boolean; sposta: (verso: -1 | 1) => void }

type RigaProps = {
  voce: VoceDellaCoda
  /** Il numero mostrato a sinistra, o le barrette se è il brano che suona. */
  numero: number | 'suona' | null
  corrente?: boolean
  /** Con la maniglia e le voci «Sposta su» e «Sposta giù». */
  riordino?: Riordino
  /** Il brano che suona non si toglie. */
  rimovibile?: boolean
  /** Le classi di chi trascina e il gesto che lo avvia. */
  extra?: string
  alPuntatoreGiu?: (e: React.PointerEvent<HTMLElement>) => void
}

/** Una voce della coda: titolo, artista, durata, e il menu «⋯» con «Togli dalla coda». */
function RigaCoda({ voce, numero, corrente = false, riordino, rimovibile = true, extra = '', alPuntatoreGiu }: RigaProps) {
  const { azione } = useComandi()
  const [menu, setMenu] = useState<Apertura>(null)
  const suona = () => azione('suona-dalla-coda', { indice: voce.indice })
  return (
    <div
      role="row"
      className={`riga ${corrente ? 'corrente' : ''} ${extra}`}
      onPointerDown={alPuntatoreGiu}
      onContextMenu={(e) => {
        if (!rimovibile) return
        e.preventDefault()
        setMenu({ x: e.clientX, y: e.clientY })
      }}
    >
      <span role="cell" className="num posizione">
        {riordino && <span className="maniglia" aria-hidden="true" />}
        {numero === 'suona' ? (
          <span className="equalizzatore" aria-label="In riproduzione" />
        ) : (
          <span className="numero">{numero ?? '▶'}</span>
        )}
        {!corrente && (
          <button className="icona suona-riga" aria-label={`Suona ${voce.voce.titolo}`} onClick={suona}>
            ▶
          </button>
        )}
      </span>
      <span role="cell" className="titolo-cella">
        <span className="titolo-testo">
          <span className="titolo">
            {corrente ? (
              <span className="titolo-nome">{voce.voce.titolo}</span>
            ) : (
              <button className="link titolo-nome" onClick={suona}>
                {voce.voce.titolo}
              </button>
            )}
          </span>
          {voce.voce.artista && <span className="artista">{voce.voce.artista}</span>}
        </span>
      </span>
      <span role="cell" className="num tempo">
        {formatMinutiSecondi(voce.voce.durata_s)}
      </span>
      <span role="cell">
        {rimovibile && (
          <MenuAzioni etichetta={`Altre azioni per ${voce.voce.titolo}`} apertura={menu} onApertura={setMenu}>
            {riordino && (
              <>
                <button role="menuitem" aria-disabled={riordino.su ? undefined : true} onClick={() => riordino.sposta(-1)}>
                  Sposta su
                </button>
                <button role="menuitem" aria-disabled={riordino.giu ? undefined : true} onClick={() => riordino.sposta(1)}>
                  Sposta giù
                </button>
              </>
            )}
            <button role="menuitem" onClick={() => azione('togli-dalla-coda', { indice: voce.indice })}>
              Togli dalla coda
            </button>
          </MenuAzioni>
        )}
      </span>
    </div>
  )
}

/** La coda come su Spotify: il brano che suona, i prossimi (si trascinano e si tolgono) e quelli già suonati. */
export function QueueView({ stato }: { stato: StatoLento }) {
  const { azione, avviso } = useComandi()
  const { playlist, salvaPlaylist } = useLibreria()
  const { suonati, corrente, prossimi } = sezioniCoda(stato.coda, stato.indice_coda)
  // il brano che sta già arrivando è come quello che suona: non si prende e non gli si passa davanti
  const fisse = vociFisse(prossimi, stato.passaggio)
  const radice = useRef<HTMLDivElement>(null)
  const sposta = (da: number, a: number) => {
    if (da < fisse || a < fisse) return
    azione('sposta-in-coda', { da: prossimi[da].indice, a: prossimi[a].indice })
  }
  // lasciare una voce su una playlist della barra la aggiunge in fondo (se non c'è già), come dagli elenchi di brani
  const suPlaylist = async (da: number, id: string) => {
    const bersaglio = playlist.find((p) => p.id === id)
    if (!bersaglio || !prossimi[da]) return
    try {
      await aggiungiAPlaylist(bersaglio, [prossimi[da].voce.id], salvaPlaylist, avviso)
    } catch (e) {
      avviso((e as Error).message)
    }
  }
  const { trascinamento, fantasma, alPuntatoreGiu } = useRiordinoRighe(radice, {
    riordina: prossimi.length - fisse > 1,
    onSposta: sposta,
    onSuPlaylist: suPlaylist,
  })

  return (
    <section className="vista">
      <header className="vista-testa">
        <h1>Coda</h1>
      </header>

      {corrente && (
        <>
          <h2 className="sezione-titolo">In riproduzione</h2>
          <div className="elenco-brani coda coda-corrente" role="table" aria-label="Brano in riproduzione">
            <RigaCoda voce={corrente} numero={stato.trasporto === 'suona' ? 'suona' : null} corrente rimovibile={false} />
          </div>
        </>
      )}

      {stato.coda.length > 0 && (
        <>
          <h2 className="sezione-titolo">Prossimi</h2>
          <div ref={radice} className="elenco-brani coda coda-prossimi ordinabile" role="table" aria-label="Prossimi brani">
            {prossimi.map((voce, i) => {
              const movibile = i >= fisse
              const segno =
                trascinamento === null || trascinamento.da === i
                  ? ''
                  : trascinamento.posto === i
                    ? 'rilascio-sopra'
                    : trascinamento.posto === prossimi.length && i === prossimi.length - 1
                      ? 'rilascio-sotto'
                      : ''
              return (
                <RigaCoda
                  key={`${voce.voce.id}-${voce.indice}`}
                  voce={voce}
                  numero={i + 1}
                  extra={`${trascinamento?.da === i ? 'trascinata' : ''} ${segno}`}
                  alPuntatoreGiu={movibile ? (e) => alPuntatoreGiu(e, i) : undefined}
                  riordino={
                    movibile
                      ? { su: i > fisse, giu: i < prossimi.length - 1, sposta: (verso) => sposta(i, i + verso) }
                      : undefined
                  }
                />
              )
            })}
            {trascinamento && (
              <div
                ref={fantasma}
                className="fantasma-riga"
                aria-hidden="true"
                style={{ transform: `translate(${trascinamento.x + 14}px, ${trascinamento.y + 10}px)` }}
              >
                {prossimi[trascinamento.da]?.voce.titolo}
              </div>
            )}
          </div>
          {prossimi.length === 0 && (
            <p className="vuoto">Dopo questo brano non c’è niente: aggiungi brani con «Metti in coda» o «Riproduci dopo».</p>
          )}
        </>
      )}

      {suonati.length > 0 && (
        <>
          <h2 className="sezione-titolo">Già suonati</h2>
          <div className="elenco-brani coda coda-suonati" role="table" aria-label="Brani già suonati">
            {suonati.map((voce) => (
              <RigaCoda key={`${voce.voce.id}-${voce.indice}`} voce={voce} numero={voce.indice + 1} />
            ))}
          </div>
        </>
      )}

      {stato.coda.length === 0 && (
        <p className="vuoto">La coda è vuota: scegli un brano dalla Libreria o suona una playlist.</p>
      )}
    </section>
  )
}
