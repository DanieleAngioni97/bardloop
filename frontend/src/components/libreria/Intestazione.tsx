import { useEffect, useState, type ReactNode } from 'react'
import { api } from '../../api'
import { coloreMedio } from '../../lib/colore'

/** Il colore della copertina, letto da un'immagine ridotta a 8×8 pixel. */
function useColore(id: string | null): string | null {
  const [colore, setColore] = useState<{ id: string; valore: string } | null>(null)
  useEffect(() => {
    if (!id) return
    const img = new Image()
    img.onload = () => {
      const tela = document.createElement('canvas')
      tela.width = tela.height = 8
      const ctx = tela.getContext('2d')
      if (!ctx) return
      ctx.drawImage(img, 0, 0, 8, 8)
      setColore({ id, valore: coloreMedio(ctx.getImageData(0, 0, 8, 8).data) })
    }
    img.src = api.copertina(id)
  }, [id])
  return colore?.id === id ? colore.valore : null
}

type Props = {
  tipo: string
  titolo: string
  copertina: ReactNode
  /** Brano da cui prendere il colore del fondo. */
  colore: string | null
  dettagli: ReactNode
  children?: ReactNode
}

/** Testa di album, playlist e artista: copertina grande, nome in insegna, fondo del colore del disco. */
export function Intestazione({ tipo, titolo, copertina, colore, dettagli, children }: Props) {
  const tinta = useColore(colore)
  return (
    <header className="intestazione" style={tinta ? { ['--tinta' as string]: tinta } : undefined}>
      <div className="intestazione-corpo">
        {copertina}
        <div className="intestazione-testo">
          <p className="tipo">{tipo}</p>
          <h1 className={titolo.length > 28 ? 'lungo' : ''}>{titolo}</h1>
          <p className="dettagli">{dettagli}</p>
        </div>
      </div>
      {children && <div className="intestazione-azioni">{children}</div>}
    </header>
  )
}
