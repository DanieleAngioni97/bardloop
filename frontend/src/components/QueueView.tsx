import type { StatoLento } from '../lib/player-store'
import { useComandi } from '../comandi'
import { formatMinutiSecondi } from '../lib/tempo'

export function QueueView({ stato }: { stato: StatoLento }) {
  const { azione } = useComandi()
  const ids = stato.coda.map((v) => v.id)
  return (
    <section className="vista">
      <header className="vista-testa">
        <h1>Coda</h1>
      </header>
      <ol className="brani-playlist">
        {stato.coda.map((v, i) => (
          <li key={`${v.id}-${i}`} className={i === stato.indice_coda ? 'corrente' : ''}>
            <button className="link" onClick={() => azione('suona-coda', { ids, indice: i })}>
              {v.titolo}
            </button>
            <span className="artista">{v.artista}</span>
            <span className="num">{formatMinutiSecondi(v.durata_s)}</span>
          </li>
        ))}
      </ol>
      {stato.coda.length === 0 && (
        <p className="vuoto">La coda è vuota: scegli un brano dalla Libreria o suona una playlist.</p>
      )}
    </section>
  )
}
