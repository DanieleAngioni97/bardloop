import { api } from '../../api'
import type { Suono } from '../../lib/soundboard'

/** Un'icona del set come maschera: prende il colore del testo intorno, mai SVG nel DOM. */
export function MascheraIcona({ url, className = 'maschera-icona' }: { url: string; className?: string }) {
  const maschera = `url("${url}")`
  return <span className={className} style={{ maskImage: maschera, WebkitMaskImage: maschera }} aria-hidden="true" />
}

/**
 * Il gettone di un riquadro: l'immagine del suono o la sua icona, sul colore scelto. `contenuto`
 * viene da `contenutoGettone` (lo calcola il riquadro, che ne ha bisogno anche per il suo aspetto);
 * un'immagine che non si carica lo dice con `onRotta` e lascia il posto all'icona.
 */
export function Gettone({
  suono,
  contenuto,
  onRotta,
}: {
  suono: Pick<Suono, 'colore'>
  contenuto: { immagine: string | null; icona: string | null } | null
  onRotta: (immagine: string) => void
}) {
  if (!contenuto) return null
  const { immagine, icona } = contenuto
  return (
    <span className={`gettone ${suono.colore ? 'colorato' : ''} ${immagine ? 'con-immagine' : ''}`} aria-hidden="true">
      {immagine ? (
        <img src={api.fileSoundboard(immagine)} alt="" draggable={false} onError={() => onRotta(immagine)} />
      ) : (
        icona && <MascheraIcona url={icona} />
      )}
    </span>
  )
}
