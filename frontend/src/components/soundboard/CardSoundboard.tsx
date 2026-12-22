import { useRef, useState } from 'react'
import type { Soundboard } from '../../lib/soundboard'
import { MenuAzioni, type Apertura } from '../MenuAzioni'
import { AvvisoNomeDoppio } from './AvvisoNomeDoppio'
import { MiniaturaSoundboard } from './MiniaturaSoundboard'

type Props = {
  tavola: Soundboard
  /** Tutte le soundboard, per avvisare dei nomi doppi */
  tavole: Soundboard[]
  suona: boolean
  onApri: () => void
  onRinomina: (nome: string) => void
  onDuplica: () => void
  onElimina: () => void
}

const suoni = (n: number) => (n === 1 ? '1 suono' : `${n} suoni`)

/**
 * Una soundboard nell'elenco: miniatura, nome, quanti suoni. Il menu «⋯» (o il tasto destro) offre
 * Apri, Rinomina sul posto, Duplica ed Elimina.
 */
export function CardSoundboard({ tavola, tavole, suona, onApri, onRinomina, onDuplica, onElimina }: Props) {
  const [apertura, setApertura] = useState<Apertura>(null)
  const [bozza, setBozza] = useState<string | null>(null)
  // dopo Invio o Esc il campo sparisce e perde il fuoco: quel blur non deve confermare un'altra volta
  const chiuso = useRef(false)

  const inizia = () => {
    chiuso.current = false
    setBozza(tavola.nome)
  }
  const chiudi = (conferma: boolean) => {
    if (chiuso.current) return
    chiuso.current = true
    const nome = (bozza ?? '').trim()
    if (conferma && nome && nome !== tavola.nome) onRinomina(nome)
    setBozza(null)
  }

  const corpo = (
    <>
      <MiniaturaSoundboard tavola={tavola} suona={suona} />
      <span className="testi">
        {bozza === null ? (
          <span className="nome">{tavola.nome}</span>
        ) : (
          <input
            className="nome-in-modifica"
            aria-label={`Nome della soundboard ${tavola.nome}`}
            autoFocus
            value={bozza}
            onFocus={(e) => e.currentTarget.select()}
            onChange={(e) => setBozza(e.target.value)}
            onBlur={() => chiudi(true)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') chiudi(true)
              if (e.key === 'Escape') {
                e.stopPropagation()
                chiudi(false)
              }
            }}
          />
        )}
        <span className={`sotto ${suona ? 'suona-ora' : ''}`}>{suona ? 'Suona ora' : suoni(tavola.suoni.length)}</span>
      </span>
    </>
  )

  return (
    <li
      className={`card-sb ${suona ? 'attiva' : ''}`}
      onContextMenu={(e) => {
        e.preventDefault()
        // da tastiera (Maiusc+F10) il puntatore non c'è: la tendina si apre sotto il «⋯»
        setApertura(e.clientX === 0 && e.clientY === 0 ? 'pulsante' : { x: e.clientX, y: e.clientY })
      }}
    >
      {bozza === null ? (
        <button className="apri" onClick={onApri}>
          {corpo}
        </button>
      ) : (
        <div className="apri in-modifica">{corpo}</div>
      )}
      {bozza !== null && (
        <AvvisoNomeDoppio nome={bozza} tavole={tavole} escludi={tavola.id} onProponi={setBozza} />
      )}
      <div className="card-menu">
        <MenuAzioni etichetta={`Altre azioni per ${tavola.nome}`} apertura={apertura} onApertura={setApertura}>
          <button role="menuitem" onClick={onApri}>
            Apri
          </button>
          <button role="menuitem" onClick={inizia}>
            Rinomina
          </button>
          <button role="menuitem" onClick={onDuplica}>
            Duplica
          </button>
          <hr />
          <button role="menuitem" className="pericolo" onClick={onElimina}>
            Elimina
          </button>
        </MenuAzioni>
      </div>
    </li>
  )
}
