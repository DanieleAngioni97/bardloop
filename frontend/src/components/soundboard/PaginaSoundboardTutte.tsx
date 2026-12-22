import { useEffect, useState } from 'react'
import { useComandi } from '../../comandi'
import { duplicaTavola, rimettiTavola } from '../../lib/elenco-soundboard'
import { perAmbientazione } from '../../lib/raccolta-soundboard'
import type { Soundboard } from '../../lib/soundboard'
import { useSoundboard } from '../../soundboard-contesto'
import { CardSoundboard } from './CardSoundboard'
import { NuovaSoundboard } from './NuovaSoundboard'

/** Quanto resta il «Annulla» dopo un'eliminazione. */
const DURATA_ANNULLA_MS = 8000

/** Tutte le soundboard a schede, come gli album, una sezione per ambientazione. */
export function PaginaSoundboardTutte() {
  const sb = useSoundboard()
  const { vai } = useComandi()
  const gruppi = perAmbientazione(sb.tavole)
  // l'ultima soundboard eliminata, finché si può ancora rimettere
  const [eliminata, setEliminata] = useState<Soundboard | null>(null)

  useEffect(() => {
    if (!eliminata) return
    const timer = window.setTimeout(() => setEliminata(null), DURATA_ANNULLA_MS)
    return () => window.clearTimeout(timer)
  }, [eliminata])

  const fallita = (e: unknown) => sb.avviso((e as Error).message)

  const elimina = (tavola: Soundboard) => {
    sb.elimina(tavola.id)
    setEliminata(tavola)
  }

  const annulla = async () => {
    if (!eliminata) return
    const tavola = eliminata
    setEliminata(null)
    try {
      await rimettiTavola(sb, tavola)
    } catch (e) {
      fallita(e)
    }
  }

  const duplica = async (tavola: Soundboard) => {
    try {
      const copia = await duplicaTavola(sb, tavola, sb.tavole)
      sb.avviso(`Creata «${copia.nome}»`)
    } catch (e) {
      fallita(e)
    }
  }

  return (
    <section className="vista">
      <header className="vista-testa">
        <h1>Soundboard</h1>
        <NuovaSoundboard>Nuova soundboard</NuovaSoundboard>
      </header>
      {gruppi.map((g) => (
        <section key={g.ambientazione} className="gruppo-soundboard" aria-label={g.ambientazione}>
          <h2>{g.ambientazione}</h2>
          <ul className="elenco-sb">
            {g.tavole.map((t) => (
              <CardSoundboard
                key={t.id}
                tavola={t}
                tavole={sb.tavole}
                suona={sb.attiva === t.id}
                onApri={() => vai({ tipo: 'soundboard', id: t.id })}
                onRinomina={(nome) => sb.aggiorna(t.id, (v) => ({ ...v, nome }))}
                onDuplica={() => void duplica(t)}
                onElimina={() => elimina(t)}
              />
            ))}
          </ul>
        </section>
      ))}
      {sb.tavole.length === 0 && (
        <p className="vuoto">Nessuna soundboard. Premi Nuova soundboard e trascina dentro i tuoi suoni.</p>
      )}
      {eliminata && (
        <div className="avviso-annulla" role="status">
          <span>Eliminata «{eliminata.nome}»</span>
          <button className="testo" onClick={() => void annulla()}>
            Annulla
          </button>
        </div>
      )}
    </section>
  )
}
