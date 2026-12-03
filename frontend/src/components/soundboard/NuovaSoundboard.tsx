import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useComandi } from '../../comandi'
import { ambientazioniUsate } from '../../lib/raccolta-soundboard'
import { useSoundboard } from '../../soundboard-contesto'

type Props = { className?: string; etichetta?: string; children: ReactNode }

/**
 * Il tasto Nuova soundboard: chiede nome e ambientazione, crea la soundboard e la apre in
 * Modifica con Cerca suoni già aperto, così si parte subito a riempirla.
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

  const crea = async () => {
    setCreo(true)
    try {
      const t = await sb.crea({ nome: nome.trim() || predefinito, ambientazione })
      finestra.current?.close()
      vai({ tipo: 'soundboard', id: t.id, nuova: true })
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
        <dialog
          ref={finestra}
          className="finestra-nuova"
          aria-labelledby="titolo-nuova-soundboard"
          onClose={() => setAperta(false)}
        >
          <form
            method="dialog"
            onSubmit={(e) => {
              e.preventDefault()
              void crea()
            }}
          >
            <h2 id="titolo-nuova-soundboard">Nuova soundboard</h2>
            <label className="ispettore-campo">
              Nome
              <input autoFocus value={nome} placeholder={predefinito} onChange={(e) => setNome(e.target.value)} />
            </label>
            <label className="ispettore-campo">
              Ambientazione
              <input
                list="ambientazioni-nuova"
                value={ambientazione}
                placeholder="Fantasy, Horror, Fantascienza…"
                onChange={(e) => setAmbientazione(e.target.value)}
              />
              <datalist id="ambientazioni-nuova">
                {ambientazioniUsate(sb.tavole).map((a) => (
                  <option key={a} value={a} />
                ))}
              </datalist>
            </label>
            <p className="spiega">Appena creata, si apre la ricerca su Freesound per riempirla.</p>
            <div className="finestra-tasti">
              <button type="button" onClick={() => finestra.current?.close()}>
                Annulla
              </button>
              <button type="submit" className="primario" disabled={creo}>
                {creo ? 'Creo…' : 'Crea e cerca suoni'}
              </button>
            </div>
          </form>
        </dialog>
      )}
    </>
  )
}
