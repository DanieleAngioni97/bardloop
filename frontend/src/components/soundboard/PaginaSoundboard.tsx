import { useState } from 'react'
import { disponibilita, nomeDaFile, nuovoId, suonoDaVariante, suoniInOrdine, tastiPerSuoni, type Soundboard, type Suono, type Variante } from '../../lib/soundboard'
import { useComandi } from '../../comandi'
import { ambientazioniUsate } from '../../lib/raccolta-soundboard'
import { useSoundboard } from '../../soundboard-contesto'
import { MAX_IMMAGINE_B } from './AspettoSuono'
import { CercaSuoni } from './CercaSuoni'
import { Ispettore } from './Ispettore'
import { Riquadro } from './Riquadro'

const soloAudio = (file: File[]) =>
  file.filter((f) => f.type.startsWith('audio/') || /\.(wav|aiff?|mp3|m4a|aac|flac|caf)$/i.test(f.name))

/**
 * Ogni file va al server, che lo copia tra i suoni e ne misura la durata. Un file rifiutato non
 * ferma gli altri: si tengono quelli riusciti e si dice quali no.
 */
async function varianti(
  file: File[],
  registra: (f: File) => Promise<Variante>,
  avviso: (testo: string) => void,
): Promise<Variante[]> {
  const audio = soloAudio(file)
  const esiti = await Promise.allSettled(audio.map(registra))
  const rifiutati = audio.filter((_, i) => esiti[i].status === 'rejected').map((f) => f.name)
  if (rifiutati.length) avviso(`Non importati: ${rifiutati.join(', ')}`)
  return esiti.flatMap((e) => (e.status === 'fulfilled' ? [e.value] : []))
}

/** `nuova`: appena creata, si apre in Modifica con Cerca suoni aperto. */
export function PaginaSoundboard({ id, nuova = false }: { id: string; nuova?: boolean }) {
  const sb = useSoundboard()
  const { vai } = useComandi()
  const tavola = sb.tavole.find((t) => t.id === id)
  const [modifica, setModifica] = useState(nuova)
  const [scelto, setScelto] = useState<string | null>(null)
  const [sopra, setSopra] = useState<string | null>(null)
  const [cerca, setCerca] = useState(nuova)

  if (!tavola) return <p className="vuoto">Questa soundboard non c'è più.</p>

  const attiva = sb.attiva === tavola.id
  const stato = attiva ? sb.stato : null
  const tasti = tastiPerSuoni(suoniInOrdine(tavola))
  const salva = (t: Soundboard) => sb.salva(t)
  const cambiaSuono = (s: Suono) => salva({ ...tavola, suoni: tavola.suoni.map((x) => (x.id === s.id ? s : x)) })

  // un file per suono; il tipo si indovina dalla durata
  const aggiungiSuoni = async (file: File[], gruppo: string) => {
    const nuove = await varianti(file, sb.registraFile, sb.avviso)
    if (!nuove.length) return
    const suoni = nuove.map((v) => suonoDaVariante(v, gruppo))
    // l'import dura qualche secondo: si aggiunge alla soundboard com'è adesso, non com'era prima
    sb.aggiorna(id, (t) => ({ ...t, suoni: [...t.suoni, ...suoni] }))
    setModifica(true)
  }

  const aggiungiVarianti = async (suono: Suono, file: File[]) => {
    const nuove = await varianti(file, sb.registraFile, sb.avviso)
    if (!nuove.length) return
    sb.aggiorna(id, (t) => ({
      ...t,
      suoni: t.suoni.map((x) => (x.id === suono.id ? { ...x, varianti: [...x.varianti, ...nuove] } : x)),
    }))
  }

  // l'immagine va prima sul server, che la copia tra i suoni; il riquadro la usa dal suo nuovo nome
  const aggiungiImmagine = async (suono: Suono, file: File) => {
    if (file.size > MAX_IMMAGINE_B) return sb.avviso(`${file.name} supera i 2 MB: scegline una più leggera.`)
    try {
      const immagine = await sb.registraImmagine(file)
      sb.aggiorna(id, (t) => ({ ...t, suoni: t.suoni.map((x) => (x.id === suono.id ? { ...x, immagine } : x)) }))
    } catch (e) {
      sb.avviso(`Immagine non importata: ${e instanceof Error ? e.message : file.name}`)
    }
  }

  const salvaScena = () => {
    if (!stato || stato.accesi.length === 0) return
    const nome = window.prompt('Nome della scena', `Scena ${tavola.scene.length + 1}`)
    if (!nome) return
    const suoni = Object.fromEntries(
      stato.accesi.map((s) => [s, stato.volumi[s] ?? tavola.suoni.find((x) => x.id === s)?.volume ?? 0.8]),
    )
    salva({ ...tavola, scene: [...tavola.scene, { id: nuovoId('scena'), nome, suoni }] })
  }

  const nuovoGruppo = () => {
    const nome = window.prompt('Nome del gruppo', `Gruppo ${tavola.gruppi.length + 1}`)
    if (nome && !tavola.gruppi.includes(nome)) salva({ ...tavola, gruppi: [...tavola.gruppi, nome] })
  }

  const suonoScelto = modifica ? tavola.suoni.find((s) => s.id === scelto) : undefined
  const vuota = tavola.suoni.length === 0
  const ambientazioni = ambientazioniUsate(sb.tavole)

  return (
    <div className={`pagina-soundboard ${suonoScelto || cerca ? 'con-ispettore' : ''}`}>
      <div className="soundboard-corpo">
        <div className="vista-testa">
          {modifica ? (
            <input
              className="titolo-in-modifica"
              aria-label="Nome della soundboard"
              value={tavola.nome}
              onChange={(e) => salva({ ...tavola, nome: e.target.value })}
            />
          ) : (
            <h1>{tavola.nome}</h1>
          )}
          <label className="interruttore" title="Mentre suona un colpo, la musica scende e poi risale da sola">
            <input
              type="checkbox"
              checked={tavola.ducking}
              onChange={(e) => salva({ ...tavola, ducking: e.target.checked })}
            />
            Abbassa la musica sotto i colpi
          </label>
          <button
            aria-pressed={cerca}
            onClick={() => {
              setCerca(!cerca)
              setScelto(null)
            }}
          >
            Cerca suoni
          </button>
          <button
            className={modifica ? 'primario' : ''}
            onClick={() => {
              setModifica(!modifica)
              setScelto(null)
            }}
          >
            {modifica ? 'Fine' : 'Modifica'}
          </button>
        </div>
        {modifica ? (
          <label className="campo-ambientazione">
            Ambientazione
            <input
              list="ambientazioni"
              value={tavola.ambientazione ?? ''}
              placeholder="Fantasy, Horror, Fantascienza…"
              onChange={(e) => salva({ ...tavola, ambientazione: e.target.value.trim() ? e.target.value : null })}
            />
            <datalist id="ambientazioni">
              {ambientazioni.map((a) => (
                <option key={a} value={a} />
              ))}
            </datalist>
          </label>
        ) : (
          tavola.ambientazione && (
            <button className="link-ambientazione" onClick={() => vai({ tipo: 'soundboard-tutte' })}>
              {tavola.ambientazione}
            </button>
          )
        )}

        {(tavola.scene.length > 0 || modifica) && (
          <section className="scene" aria-label="Scene">
            {tavola.scene.map((sc) => (
              <span key={sc.id} className="scena-voce">
                <button
                  className={`scena ${stato?.scena === sc.id ? 'attiva' : ''}`}
                  aria-pressed={stato?.scena === sc.id}
                  onClick={() => sb.scena(tavola.id, sc.id)}
                  title={`Accende: ${Object.keys(sc.suoni)
                    .map((s) => tavola.suoni.find((x) => x.id === s)?.nome)
                    .filter(Boolean)
                    .join(', ')}`}
                >
                  {sc.nome}
                </button>
                {modifica && (
                  <button
                    className="icona"
                    aria-label={`Elimina la scena ${sc.nome}`}
                    onClick={() => salva({ ...tavola, scene: tavola.scene.filter((x) => x.id !== sc.id) })}
                  >
                    ×
                  </button>
                )}
              </span>
            ))}
            {modifica && (
              <button
                className="scena nuova"
                onClick={salvaScena}
                disabled={!stato || stato.accesi.length === 0}
                title="Accendi i suoni che vuoi nella scena, poi salvala"
              >
                Salva i suoni accesi come scena
              </button>
            )}
          </section>
        )}

        {vuota ? (
          <label
            className={`soundboard-vuota ${sopra ? 'sopra' : ''}`}
            onDragOver={(e) => {
              e.preventDefault()
              setSopra('vuota')
            }}
            onDragLeave={() => setSopra(null)}
            onDrop={(e) => {
              e.preventDefault()
              setSopra(null)
              aggiungiSuoni([...e.dataTransfer.files], tavola.gruppi[0] ?? 'Suoni')
            }}
          >
            <strong>Trascina qui i file audio</strong>
            <span>Un riquadro per file. Sotto i 10 secondi diventano colpi, gli altri loop; si cambia con un clic.</span>
            <span className="pulsante-file">Oppure scegli i file…</span>
            <input
              type="file"
              accept="audio/*"
              multiple
              onChange={(e) => aggiungiSuoni([...(e.target.files ?? [])], tavola.gruppi[0] ?? 'Suoni')}
            />
          </label>
        ) : (
          tavola.gruppi.map((g) => {
            const suoni = tavola.suoni.filter((s) => s.gruppo === g)
            if (!suoni.length && !modifica) return null
            return (
              <section
                key={g}
                className={`gruppo-suoni ${sopra === g ? 'sopra' : ''}`}
                onDragOver={(e) => {
                  e.preventDefault()
                  setSopra(g)
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node)) setSopra(null)
                }}
                onDrop={(e) => {
                  e.preventDefault()
                  setSopra(null)
                  aggiungiSuoni([...e.dataTransfer.files], g)
                }}
              >
                <h2>{g}</h2>
                <div className="griglia-suoni">
                  {suoni.map((s) => (
                    <Riquadro
                      key={s.id}
                      suono={s}
                      tasto={tasti.get(s.id)}
                      acceso={stato?.accesi.includes(s.id) ?? false}
                      colpi={stato?.colpi.filter((c) => c.suono === s.id) ?? []}
                      volume={stato?.volumi[s.id] ?? s.volume}
                      modifica={modifica}
                      selezionato={scelto === s.id && modifica}
                      disponibile={disponibilita(s, sb.file)}
                      onPremi={() => (modifica ? setScelto(s.id) : sb.premi(tavola.id, s.id))}
                      onVolume={(v) => sb.volumeSuono(tavola.id, s.id, v)}
                      onFile={(file) => aggiungiVarianti(s, file)}
                    />
                  ))}
                  {modifica && (
                    <label className="riquadro aggiungi">
                      <span>+ Aggiungi suoni</span>
                      <span className="aiuto">o trascinali qui</span>
                      <input
                        type="file"
                        accept="audio/*"
                        multiple
                        onChange={(e) => {
                          aggiungiSuoni([...(e.target.files ?? [])], g)
                          e.target.value = ''
                        }}
                      />
                    </label>
                  )}
                </div>
              </section>
            )
          })
        )}

        {modifica && (
          <div className="soundboard-fondo">
            <button onClick={nuovoGruppo}>Nuovo gruppo</button>
            <button
              className="elimina"
              onClick={() => {
                if (!window.confirm(`Eliminare la soundboard "${tavola.nome}"? I file audio restano dove sono.`)) return
                sb.elimina(tavola.id)
                vai({ tipo: 'album' })
              }}
            >
              Elimina la soundboard
            </button>
          </div>
        )}
      </div>

      {cerca && !suonoScelto && (
        <CercaSuoni
          gruppi={tavola.gruppi}
          onAggiungi={(v, { gruppo, tipo, nome }) =>
            // lo scaricamento dura qualche secondo: si aggiunge alla soundboard com'è adesso
            sb.aggiorna(id, (t) => ({
              ...t,
              gruppi: t.gruppi.includes(gruppo) ? t.gruppi : [...t.gruppi, gruppo],
              suoni: [...t.suoni, { ...suonoDaVariante(v, gruppo, tipo), nome: nome.trim() || nomeDaFile(v.file) }],
            }))
          }
          onChiudi={() => setCerca(false)}
        />
      )}

      {suonoScelto && (
        <Ispettore
          key={suonoScelto.id}
          suono={suonoScelto}
          gruppi={tavola.gruppi}
          onCambia={cambiaSuono}
          onAggiungiFile={(file) => aggiungiVarianti(suonoScelto, file)}
          onImmagine={(file) => aggiungiImmagine(suonoScelto, file)}
          onElimina={() => {
            salva({ ...tavola, suoni: tavola.suoni.filter((x) => x.id !== suonoScelto.id) })
            setScelto(null)
          }}
          onChiudi={() => setScelto(null)}
        />
      )}
    </div>
  )
}
