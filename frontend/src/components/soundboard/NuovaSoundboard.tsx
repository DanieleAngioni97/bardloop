import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useComandi } from '../../comandi'
import { ambientazioniUsate } from '../../lib/raccolta-soundboard'
import type { Soundboard } from '../../lib/soundboard'
import { useSoundboard } from '../../soundboard-contesto'
import { AvvisoNomeDoppio } from './AvvisoNomeDoppio'

type Props = { className?: string; etichetta?: string; children: ReactNode }

type FormProps = {
  nome: string
  ambientazione: string
  predefinito: string
  ambientazioni: string[]
  tavole: Soundboard[]
  creo: boolean
  onNome: (nome: string) => void
  onAmbientazione: (ambientazione: string) => void
  onAnnulla: () => void
  /** `cerca`: dopo averla creata apre la ricerca dei suoni */
  onCrea: (cerca: boolean) => void
}

/** Il modulo di «Nuova soundboard»: «Crea» è la strada principale, «Crea e cerca suoni» quella in più. */
export function FormNuovaSoundboard({ nome, ambientazione, predefinito, ambientazioni, tavole, creo, onNome, onAmbientazione, onAnnulla, onCrea }: FormProps) {
  return (
    <form
      method="dialog"
      onSubmit={(e) => {
        e.preventDefault()
        onCrea(false)
      }}
    >
      <h2 id="titolo-nuova-soundboard">Nuova soundboard</h2>
      <label className="ispettore-campo">
        Nome
        <input autoFocus value={nome} placeholder={predefinito} onChange={(e) => onNome(e.target.value)} />
      </label>
      <AvvisoNomeDoppio nome={nome} tavole={tavole} onProponi={onNome} />
      <label className="ispettore-campo">
        Ambientazione
        <input
          list="ambientazioni-nuova"
          value={ambientazione}
          placeholder="Fantasy, Horror, Fantascienza…"
          onChange={(e) => onAmbientazione(e.target.value)}
        />
        <datalist id="ambientazioni-nuova">
          {ambientazioni.map((a) => (
            <option key={a} value={a} />
          ))}
        </datalist>
      </label>
      <p className="spiega">Dopo la creazione la riempi trascinando i tuoi file, oppure cercando suoni su Freesound.</p>
      <div className="finestra-tasti">
        <button type="button" className="annulla" onClick={onAnnulla}>
          Annulla
        </button>
        <button type="button" disabled={creo} onClick={() => onCrea(true)}>
          Crea e cerca suoni
        </button>
        <button type="submit" className="primario" disabled={creo}>
          {creo ? 'Creo…' : 'Crea'}
        </button>
      </div>
    </form>
  )
}

/**
 * Il tasto Nuova soundboard: chiede nome e ambientazione, crea la soundboard e la apre in Modifica
 * (è vuota: si costruisce). Con «Crea e cerca suoni» si apre anche la ricerca.
 */
export function NuovaSoundboard({ className, etichetta, children }: Props) {
  const sb = useSoundboard()
  const { vai } = useComandi()
  const finestra = useRef<HTMLDialogElement>(null)
  // la finestra esiste solo da aperta: i tasti sono due (barra e pagina), i campi uno solo
  const [aperta, setAperta] = useState(false)
  const [nome, setNome] = useState('')
  const [ambientazione, setAmbientazione] = useState('')
  const [creo, setCreo] = useState(false)
  const predefinito = `Soundboard ${sb.tavole.length + 1}`

  useEffect(() => {
    if (aperta) finestra.current?.showModal()
  }, [aperta])

  const apri = () => {
    setNome('')
    setAmbientazione('')
    setAperta(true)
  }

  const crea = async (cerca: boolean) => {
    setCreo(true)
    try {
      const t = await sb.crea({ nome: nome.trim() || predefinito, ambientazione })
      finestra.current?.close()
      vai({ tipo: 'soundboard', id: t.id, nuova: true, ...(cerca ? { cerca: true } : {}) })
    } catch (e) {
      sb.avviso((e as Error).message)
    } finally {
      setCreo(false)
    }
  }

  return (
    <>
      <button className={className} onClick={apri} aria-label={etichetta} title={etichetta}>
        {children}
      </button>
      {aperta && (
        <dialog ref={finestra} className="finestra-nuova" aria-labelledby="titolo-nuova-soundboard" onClose={() => setAperta(false)}>
          <FormNuovaSoundboard
            nome={nome}
            ambientazione={ambientazione}
            predefinito={predefinito}
            ambientazioni={ambientazioniUsate(sb.tavole)}
            tavole={sb.tavole}
            creo={creo}
            onNome={setNome}
            onAmbientazione={setAmbientazione}
            onAnnulla={() => finestra.current?.close()}
            onCrea={(cerca) => void crea(cerca)}
          />
        </dialog>
      )}
    </>
  )
}
