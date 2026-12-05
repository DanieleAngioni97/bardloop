import { useEffect, useRef, useState, type CSSProperties, type Ref } from 'react'
import { NOME_TIPO, type Colpo, type Suono } from '../../lib/soundboard'
import { contenutoGettone, stileColore } from '../../lib/icone-suoni'
import { Gettone } from './Gettone'

/** Dove aprire il menu del riquadro: il clic destro, o il riquadro stesso se si è arrivati dalla tastiera. */
export type EventoMenu = { clientX: number; clientY: number; daTastiera?: boolean; preventDefault: () => void }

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
  /** Il clic, e Invio o Spazio sul riquadro: in Suona lancia, in Modifica seleziona */
  onPremi: () => void
  onVolume: (v: number) => void
  /** File trascinati dal disco sul riquadro (se la griglia non li gestisce da sé) */
  onFile?: (file: File[]) => void
  /** Invio sul riquadro; senza, Invio fa come il clic */
  onInvio?: () => void
  /** Doppio clic (in Modifica rinomina sul posto) */
  onDoppioClic?: () => void
  /** Clic destro, o tasto Menu, sul riquadro */
  onMenu?: (evento: EventoMenu, id: string) => void
  /** Il nome diventa un campo: Invio conferma (nome), Esc annulla (null) */
  rinomina?: boolean
  onRinomina?: (nome: string | null) => void
  /** Classi in più (stati del trascinamento) e stile (scostamento d'anteprima) */
  classe?: string
  stile?: CSSProperties
  /** La copia che segue il puntatore o fa da anteprima: niente tasti, niente eventi */
  fantasma?: boolean
  ref?: Ref<HTMLDivElement>
}

const IconaPresa = () => (
  <svg viewBox="0 0 7 10" aria-hidden="true">
    <circle cx="1.5" cy="1.5" r="1.1" />
    <circle cx="5.5" cy="1.5" r="1.1" />
    <circle cx="1.5" cy="5" r="1.1" />
    <circle cx="5.5" cy="5" r="1.1" />
    <circle cx="1.5" cy="8.5" r="1.1" />
    <circle cx="5.5" cy="8.5" r="1.1" />
  </svg>
)

/** Il nome del suono come campo: Invio o uscita confermano, Esc annulla. */
function CampoNome({ nome, onFine }: { nome: string; onFine: (nome: string | null) => void }) {
  const campo = useRef<HTMLInputElement>(null)
  const finito = useRef(false)
  useEffect(() => {
    campo.current?.focus()
    campo.current?.select()
  }, [])
  const fine = (valore: string | null) => {
    if (finito.current) return
    finito.current = true
    onFine(valore)
  }
  return (
    <input
      ref={campo}
      type="text"
      className="riquadro-nome-campo"
      defaultValue={nome}
      aria-label="Nome del suono"
      onKeyDown={(e) => {
        // Esc e Invio qui chiudono il campo e basta: non arrivano al resto della pagina
        e.stopPropagation()
        if (e.key === 'Enter') {
          e.preventDefault()
          fine(e.currentTarget.value)
        }
        if (e.key === 'Escape') {
          e.preventDefault()
          fine(null)
        }
      }}
      onBlur={(e) => fine(e.currentTarget.value)}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
    />
  )
}

/** Un suono della soundboard: si preme per suonarlo; in modifica si seleziona, si sposta e si rinomina. */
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
  onInvio,
  onDoppioClic,
  onMenu,
  rinomina = false,
  onRinomina,
  classe,
  stile,
  fantasma = false,
  ref,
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
    modifica ? 'in-modifica' : '',
    fantasma ? 'fantasma' : '',
    classe ?? '',
  ]
    .filter(Boolean)
    .join(' ')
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
  const etichetta = `${suono.nome}, ${NOME_TIPO[suono.tipo].toLowerCase()}${stato}${tasto ? `, tasto ${tasto.toUpperCase()}` : ''}`

  return (
    <div
      ref={ref}
      data-id={fantasma ? undefined : suono.id}
      className={classi}
      style={{ ['--dissolvenza' as string]: `${suono.dissolvenza_ms}ms`, ...stileColore(suono.colore), ...stile }}
      aria-hidden={fantasma ? true : undefined}
      onContextMenu={(e) => {
        if (!onMenu || fantasma) return
        e.preventDefault()
        onMenu(e, suono.id)
      }}
      onDragOver={onFile ? (e) => modifica && e.preventDefault() : undefined}
      onDrop={
        onFile
          ? (e) => {
              if (!modifica) return
              e.preventDefault()
              e.stopPropagation()
              onFile([...e.dataTransfer.files])
            }
          : undefined
      }
    >
      <div
        className="riquadro-tocco"
        role={rinomina ? undefined : 'button'}
        tabIndex={fantasma || rinomina ? undefined : 0}
        aria-pressed={suono.tipo === 'colpo' || modifica ? undefined : acceso}
        aria-current={modifica && selezionato ? 'true' : undefined}
        aria-label={rinomina ? undefined : etichetta}
        title={suono.nome}
        onClick={fantasma || rinomina ? undefined : onPremi}
        onDoubleClick={fantasma || rinomina ? undefined : onDoppioClic}
        onKeyDown={(e) => {
          if (fantasma || rinomina || e.target !== e.currentTarget) return
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            if (e.key === 'Enter' && onInvio) onInvio()
            else onPremi()
          } else if (onMenu && (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10'))) {
            e.preventDefault()
            const r = e.currentTarget.getBoundingClientRect()
            onMenu({ clientX: r.left + 20, clientY: r.top + 30, daTastiera: true, preventDefault: () => {} }, suono.id)
          }
        }}
      >
        <span className="riquadro-testa">
          {tasto ? <kbd>{tasto.toUpperCase()}</kbd> : <span />}
          <span className="riquadro-tipo">
            {NOME_TIPO[suono.tipo]}
            {varianti > 1 && <span className="riquadro-varianti"> ×{varianti}</span>}
            {modifica && (
              <span className="riquadro-presa">
                <IconaPresa />
              </span>
            )}
          </span>
        </span>
        <span className="riquadro-medio">
          <Gettone suono={suono} contenuto={contenuto} onRotta={setRotta} />
          <span className="riquadro-nome">
            {rinomina && onRinomina ? <CampoNome nome={suono.nome} onFine={onRinomina} /> : suono.nome}
          </span>
        </span>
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
      </div>
      {modifica || fantasma ? (
        <span className="riquadro-volume-fermo" aria-hidden="true">
          <span style={{ width: `${Math.round(volume * 100)}%` }} />
        </span>
      ) : (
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
