import { useState } from 'react'
import { api } from '../../api'

type Props = {
  /** Id del brano da cui prendere l'immagine; null = nessuna copertina. */
  id: string | null
  titolo: string
  className?: string
}

/** L'immagine del disco; senza immagine, l'iniziale del titolo su fondo asfalto. */
export function Copertina({ id, titolo, className = '' }: Props) {
  const [rotta, setRotta] = useState<string | null>(null)
  if (!id || rotta === id) {
    return (
      <div className={`copertina vuota ${className}`} aria-hidden="true">
        {titolo.trim().charAt(0).toUpperCase() || '♪'}
      </div>
    )
  }
  return (
    <img
      className={`copertina ${className}`}
      src={api.copertina(id)}
      alt=""
      loading="lazy"
      onError={() => setRotta(id)}
    />
  )
}

/** Fino a quattro copertine diverse in un quadrato, come le playlist di Spotify. */
export function Mosaico({ ids, titolo, className = '' }: { ids: string[]; titolo: string; className?: string }) {
  if (ids.length < 4) return <Copertina id={ids[0] ?? null} titolo={titolo} className={className} />
  return (
    <div className={`copertina mosaico ${className}`} aria-hidden="true">
      {ids.slice(0, 4).map((id) => (
        <Copertina key={id} id={id} titolo={titolo} />
      ))}
    </div>
  )
}
