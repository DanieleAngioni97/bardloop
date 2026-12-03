import { useComandi } from '../../comandi'
import { perAmbientazione } from '../../lib/raccolta-soundboard'
import { useSoundboard } from '../../soundboard-contesto'
import { NuovaSoundboard } from './NuovaSoundboard'

const TASTI_ICONA = 9

/** La copertina di una soundboard: i suoi tasti, pieni quanti sono i suoni (al massimo 9). */
export function CopertinaSoundboard({ suoni, suona }: { suoni: number; suona: boolean }) {
  return (
    <span className={`copertina soundboard grande ${suona ? 'suona' : ''}`} aria-hidden="true">
      <span className="tasti-copertina">
        {Array.from({ length: TASTI_ICONA }, (_, i) => (
          <span key={i} className={i < suoni ? 'pieno' : ''} />
        ))}
      </span>
    </span>
  )
}

/** Tutte le soundboard a schede, come gli album, una sezione per ambientazione. */
export function PaginaSoundboardTutte() {
  const sb = useSoundboard()
  const { vai } = useComandi()
  const gruppi = perAmbientazione(sb.tavole)
  return (
    <section className="vista">
      <header className="vista-testa">
        <h1>Soundboard</h1>
        <NuovaSoundboard>Nuova soundboard</NuovaSoundboard>
      </header>
      {gruppi.map((g) => (
        <section key={g.ambientazione} className="gruppo-soundboard" aria-label={g.ambientazione}>
          <h2>{g.ambientazione}</h2>
          <ul className="griglia">
            {g.tavole.map((t) => {
              const suona = sb.attiva === t.id
              return (
                <li key={t.id} className="scheda-album">
                  <button className="apri" onClick={() => vai({ tipo: 'soundboard', id: t.id })}>
                    <CopertinaSoundboard suoni={t.suoni.length} suona={suona} />
                    <span className="nome">{t.nome}</span>
                    <span className="sotto">
                      {suona ? 'Suona ora' : t.suoni.length === 1 ? '1 suono' : `${t.suoni.length} suoni`}
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        </section>
      ))}
      {sb.tavole.length === 0 && (
        <p className="vuoto">Nessuna soundboard. Premi Nuova soundboard e trascina dentro i tuoi suoni.</p>
      )}
    </section>
  )
}
