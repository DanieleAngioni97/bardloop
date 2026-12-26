import { useEstensioni, type PannelloExtra, type PropsPannello, type PropsStrato } from '../lib/estensioni'

/** Il pulsante della testata di un pannello aggiuntivo. */
function PulsantePannello({
  pannello,
  aperto,
  onClic,
}: {
  pannello: PannelloExtra
  aperto: boolean
  onClic: () => void
}) {
  return (
    <button className="icona" aria-pressed={aperto} data-apre-pannello aria-label={pannello.etichetta} title={pannello.etichetta} onClick={onClic}>
      {pannello.icona}
    </button>
  )
}

/** I pulsanti dei pannelli aggiuntivi, nella testata dell'editor; con nessuna estensione, niente. */
export function PulsantiPannelliExtra({ aperto, onScegli }: { aperto: string | null; onScegli: (id: string | null) => void }) {
  return useEstensioni().map((e) =>
    e.pannello ? (
      <PulsantePannello
        key={e.pannello.id}
        pannello={e.pannello}
        aperto={aperto === e.pannello.id}
        onClic={() => onScegli(aperto === e.pannello!.id ? null : e.pannello!.id)}
      />
    ) : null,
  )
}

/** Il pannello aggiuntivo aperto, se l'id è di uno di loro; sotto la testata, come il registro. */
export function PannelloExtraAperto({
  id,
  branoId,
  sporco,
}: { id: string | null } & PropsPannello) {
  const pannello = useEstensioni().find((e) => e.pannello && e.pannello.id === id)?.pannello
  if (!pannello) return null
  const { Componente } = pannello
  return (
    <div className="pannello-editor pannello-extra" role="dialog" aria-label={pannello.etichetta}>
      <Componente branoId={branoId} sporco={sporco} />
    </div>
  )
}

/** Gli strati aggiuntivi dell'onda: segni disegnati dentro l'onda, in posizione assoluta. */
export function StratiExtra(props: PropsStrato) {
  return useEstensioni().map((e) => (e.strato ? <e.strato key={e.id} {...props} /> : null))
}
