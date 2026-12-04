import { useState } from 'react'
import { NOME_TIPO, type Colpo, type Suono } from '../../lib/soundboard'
import { contenutoGettone, stileColore } from '../../lib/icone-suoni'
import { Gettone } from './Gettone'

type Props = {
  suono: Suono
  tasto: string | undefined
  acceso: boolean
  colpi: Colpo[]
  volume: number
  modifica: boolean
  selezionato: boolean
  /** Nel motore: un suono che manca o si sta caricando non suona */
  disponibile: 'pronto' | 'caricamento' | 'errore'
  onPremi: () => void
  onVolume: (v: number) => void
  onFile: (file: File[]) => void
}

/** Un suono della soundboard: si preme per suonarlo; in modifica si seleziona. */
export function Riquadro({
  suono,
  tasto,
  acceso,
  colpi,
  volume,
  modifica,
  selezionato,
  disponibile,
  onPremi,
  onVolume,
  onFile,
}: Props) {
  const ultimo = colpi.at(-1)
  // l'immagine che non si è caricata: il riquadro lo sa, così non riserva il posto di un gettone assente
  const [rotta, setRotta] = useState<string | null>(null)
  const contenuto = contenutoGettone(suono, rotta)
  const classi = [
    'riquadro',
    `tipo-${suono.tipo}`,
    acceso ? 'acceso' : '',
    colpi.length ? 'suona' : '',
    selezionato ? 'selezionato' : '',
    disponibile === 'pronto' ? '' : `non-pronto ${disponibile}`,
    contenuto ? 'con-gettone' : '',
    suono.colore ? 'colorato' : '',
  ].join(' ')
  const varianti = suono.varianti.length
  const stato =
    disponibile === 'errore'
      ? ', file mancante'
      : disponibile === 'caricamento'
        ? ', in caricamento'
        : suono.tipo === 'colpo'
          ? ''
          : acceso
            ? ', acceso'
            : ', spento'

  return (
    <div
      className={classi}
      style={{ ['--dissolvenza' as string]: `${suono.dissolvenza_ms}ms`, ...stileColore(suono.colore) }}
      onDragOver={(e) => modifica && e.preventDefault()}
      onDrop={(e) => {
        if (!modifica) return
        e.preventDefault()
        e.stopPropagation()
        onFile([...e.dataTransfer.files])
      }}
    >
      <button
        className="riquadro-tocco"
        onClick={onPremi}
        aria-pressed={suono.tipo === 'colpo' || modifica ? undefined : acceso}
        aria-label={`${suono.nome}, ${NOME_TIPO[suono.tipo].toLowerCase()}${stato}${tasto ? `, tasto ${tasto.toUpperCase()}` : ''}`}
        title={suono.nome}
      >
        <span className="riquadro-testa">
          {tasto && <kbd>{tasto.toUpperCase()}</kbd>}
          <span className="riquadro-tipo">
            {NOME_TIPO[suono.tipo]}
            {varianti > 1 && <span className="riquadro-varianti"> ×{varianti}</span>}
          </span>
        </span>
        <Gettone suono={suono} contenuto={contenuto} onRotta={setRotta} />
        <span className="riquadro-nome">{suono.nome}</span>
        <span className="riquadro-vita" aria-hidden="true">
          {disponibile !== 'pronto' && (
            <span className="riquadro-stato">{disponibile === 'errore' ? 'File mancante' : 'Caricamento…'}</span>
          )}
          {disponibile === 'pronto' && suono.tipo === 'loop' && <span className="vita-onda" />}
          {disponibile === 'pronto' && suono.tipo === 'colpo' && ultimo && (
            <span
              key={ultimo.inizio_ms}
              className="vita-scorre"
              style={{ animationDuration: `${ultimo.fine_ms - ultimo.inizio_ms}ms` }}
            />
          )}
          {suono.tipo === 'colpo' && colpi.length > 1 && <span className="vita-quanti">{colpi.length}</span>}
          {disponibile === 'pronto' && suono.tipo === 'sparso' && (
            <span className="vita-punti">
              {[0, 1, 2, 3, 4].map((i) => (
                <span key={i} />
              ))}
            </span>
          )}
        </span>
      </button>
      {!modifica && (
        <input
          className="riquadro-volume"
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={volume}
          aria-label={`Volume di ${suono.nome}`}
          title={`Volume ${Math.round(volume * 100)}%`}
          onChange={(e) => onVolume(Number(e.target.value))}
        />
      )}
    </div>
  )
}
