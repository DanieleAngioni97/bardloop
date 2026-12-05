import { useEffect, useState, type ReactElement } from 'react'
import { durataAvviso } from '../../lib/pagina-soundboard'

/** Un avviso della pagina: cosa è successo e, se si può tornare indietro, come. */
export type AvvisoPagina = { id: number; testo: string; annulla?: () => void }

/** L'avviso com'è disegnato; `tastoAnnulla` è il tasto scritto per il sistema («Cmd+Z»). */
export function VistaAvviso({
  avviso,
  tastoAnnulla,
  onMouse,
}: {
  avviso: AvvisoPagina | null
  tastoAnnulla: string
  onMouse?: (sopra: boolean) => void
}): ReactElement | null {
  if (!avviso) return null
  return (
    <div className="avvisi-pagina">
      <div
        key={avviso.id}
        className="avviso-pagina"
        role="status"
        onMouseEnter={() => onMouse?.(true)}
        onMouseLeave={() => onMouse?.(false)}
      >
        <span>{avviso.testo}</span>
        {avviso.annulla && (
          <button onClick={avviso.annulla}>
            Annulla <kbd>{tastoAnnulla}</kbd>
          </button>
        )}
      </div>
    </div>
  )
}

/**
 * Sostituisce le conferme: l'azione è già fatta e l'avviso dice come disfarla. Si chiude da solo;
 * col mouse sopra resta, e quando se ne va il tempo riparte. Un avviso nuovo riparte da capo.
 */
export function AvvisoAnnulla(props: { avviso: AvvisoPagina | null; tastoAnnulla: string; onChiudi: () => void }) {
  return <AvvisoConTempo key={props.avviso?.id ?? 'nessuno'} {...props} />
}

function AvvisoConTempo({ avviso, tastoAnnulla, onChiudi }: { avviso: AvvisoPagina | null; tastoAnnulla: string; onChiudi: () => void }) {
  const [sopra, setSopra] = useState(false)
  const attivo = avviso !== null
  const conAnnulla = Boolean(avviso?.annulla)
  useEffect(() => {
    if (!attivo || sopra) return
    const t = window.setTimeout(onChiudi, durataAvviso(conAnnulla))
    return () => window.clearTimeout(t)
  }, [attivo, conAnnulla, sopra, onChiudi])
  return <VistaAvviso avviso={avviso} tastoAnnulla={tastoAnnulla} onMouse={setSopra} />
}
