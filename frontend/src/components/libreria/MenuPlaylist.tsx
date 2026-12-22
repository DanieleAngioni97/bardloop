import type { Playlist } from '../../api'
import { MenuAzioni, type Apertura } from '../MenuAzioni'
import { useAzioniPlaylist } from './azioniPlaylist'

type Props = {
  playlist: Playlist
  apertura: Apertura
  onApertura: (apertura: Apertura) => void
  onRinomina: () => void
  /** Dopo che la playlist è stata eliminata davvero (la conferma è stata data) */
  dopoElimina: () => void
}

/** Le azioni di una playlist (Rinomina, Elimina): le stesse dalla barra laterale e dalla pagina della playlist. */
export function MenuPlaylist({ playlist, apertura, onApertura, onRinomina, dopoElimina }: Props) {
  const { elimina } = useAzioniPlaylist()
  return (
    <MenuAzioni etichetta={`Altre azioni per ${playlist.nome}`} apertura={apertura} onApertura={onApertura}>
      <button role="menuitem" onClick={onRinomina}>
        Rinomina
      </button>
      <button
        role="menuitem"
        className="pericolo"
        onClick={async () => {
          if (await elimina(playlist)) dopoElimina()
        }}
      >
        Elimina
      </button>
    </MenuAzioni>
  )
}
