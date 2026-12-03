import { useEffect, useRef, useState } from 'react'
import { api, type RisultatoFreesound, type StatoFreesound } from '../../api'
import { useComandi } from '../../comandi'
import { NOME_TIPO, type TipoSuono, type Variante } from '../../lib/soundboard'
import {
  conAvanzamento,
  DURATE,
  FILTRI_VUOTI,
  formatPeso,
  ORDINI,
  pesoTotale,
  scaricaSelezione,
  testoAvanzamento,
  voceSelezione,
  type Avanzamento,
  type FiltriFreesound,
  type Ordine,
  type VoceSelezione,
} from '../../lib/freesound'
import { formatMinutiSecondi } from '../../lib/tempo'

const TIPI: TipoSuono[] = ['loop', 'colpo', 'sparso']

const quanti = (n: number) => (n === 1 ? '1 suono CC0' : `${n} suoni CC0`)

/** Cosa mostra la lista: i risultati di un testo cercato o i suoni simili a uno. */
type Ricerca = { testo: string } | { simili: number; nome: string }

type Props = {
  gruppi: string[]
  onAggiungi: (v: Variante, voce: VoceSelezione) => void
  onChiudi: () => void
}

/**
 * Cerca suoni CC0 su Freesound, li fa ascoltare (anteprima mp3 dalla finestra dell'app, non dal
 * motore: Pd non legge un audio in streaming), li raccoglie in una selezione e li scarica tutti
 * insieme nella soundboard aperta.
 */
export function CercaSuoni({ gruppi, onAggiungi, onChiudi }: Props) {
  const { vai, avviso } = useComandi()
  const [stato, setStato] = useState<StatoFreesound | null>(null)
  const [testo, setTesto] = useState('')
  const [filtri, setFiltri] = useState<FiltriFreesound>(FILTRI_VUOTI)
  const [cercato, setCercato] = useState<{ ricerca: Ricerca; pagina: number } | null>(null)
  const [risultati, setRisultati] = useState<RisultatoFreesound[]>([])
  const [totale, setTotale] = useState(0)
  const [altri, setAltri] = useState(false)
  const [cerca, setCerca] = useState(false)
  const [gruppo, setGruppo] = useState(gruppi[0] ?? 'Suoni')
  const [ascolto, setAscolto] = useState<number | null>(null)
  const [selezione, setSelezione] = useState<VoceSelezione[]>([])
  // durante lo scaricamento: a che voce siamo, su quante
  const [scarico, setScarico] = useState<[number, number] | null>(null)
  // quanto è arrivato dell'originale che il server sta scaricando
  const [inCorso, setInCorso] = useState<{ id: number; a: Avanzamento } | null>(null)
  const [aggiunti, setAggiunti] = useState<Set<number>>(new Set())
  const audio = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    api.freesound().then(setStato).catch((e: Error) => avviso(e.message))
  }, [avviso])

  // chiudendo il pannello l'anteprima si ferma
  useEffect(() => () => audio.current?.pause(), [])

  const carica = async (ricerca: Ricerca, pagina: number, conFiltri = filtri) => {
    setCerca(true)
    try {
      const trovati =
        'testo' in ricerca
          ? await api.cercaFreesound(ricerca.testo, pagina, conFiltri)
          : await api.similiFreesound(ricerca.simili, pagina)
      setRisultati((prima) => (pagina === 1 ? trovati.risultati : [...prima, ...trovati.risultati]))
      // i simili arrivano già filtrati per licenza, pagina per pagina: si sommano
      setTotale((prima) => (pagina === 1 || 'testo' in ricerca ? trovati.totale : prima + trovati.totale))
      setAltri(trovati.altri)
      setCercato({ ricerca, pagina })
    } catch (e) {
      avviso((e as Error).message)
    } finally {
      setCerca(false)
    }
  }

  const ascolta = (r: RisultatoFreesound) => {
    const lettore = (audio.current ??= new Audio())
    if (ascolto === r.id) {
      lettore.pause()
      setAscolto(null)
      return
    }
    lettore.src = r.anteprima
    lettore.onended = () => setAscolto(null)
    lettore.play().catch((e: Error) => {
      avviso(`Anteprima non disponibile: ${e.message}`)
      setAscolto(null)
    })
    setAscolto(r.id)
  }

  // un filtro cambiato rifà subito la ricerca per testo
  const filtra = (cambio: Partial<FiltriFreesound>) => {
    const nuovi = { ...filtri, ...cambio }
    setFiltri(nuovi)
    if (testo.trim()) void carica({ testo: testo.trim() }, 1, nuovi)
  }

  const scelta = (id: number) => selezione.find((v) => v.risultato.id === id)

  const scegli = (r: RisultatoFreesound) =>
    setSelezione((prima) =>
      scelta(r.id) ? prima.filter((v) => v.risultato.id !== r.id) : [...prima, voceSelezione(r, filtri.tipo, gruppo)],
    )

  const cambiaVoce = (id: number, cambio: Partial<VoceSelezione>) =>
    setSelezione((prima) => prima.map((v) => (v.risultato.id === id ? { ...v, ...cambio } : v)))

  const aggiungiTutti = async () => {
    const scarica = conAvanzamento(api.scaricaFreesound, api.scaricamentoFreesound, (id, a) =>
      setInCorso(a ? { id, a } : null),
    )
    const fallite = await scaricaSelezione(
      selezione,
      scarica,
      ({ anteprima, ...variante }, voce) => {
        onAggiungi(variante, voce)
        setAggiunti((prima) => new Set(prima).add(voce.risultato.id))
        if (anteprima) avviso(`${voce.nome}: l'originale è in un formato che il motore non legge, aggiunta l'anteprima mp3`)
      },
      (n, di) => setScarico([n, di]),
    )
    setScarico(null)
    setInCorso(null)
    // restano solo le voci non scaricate, con il motivo: si riprova o si tolgono
    setSelezione(fallite)
  }

  const peso = pesoTotale(selezione)
  const corrente = scarico ? selezione[scarico[0] - 1]?.risultato.id : undefined
  // la voce che si sta scaricando ha un avanzamento, anche prima che arrivi il primo dato
  const avanzamentoDi = (id: number): Avanzamento | 'attesa' | null =>
    id !== corrente ? null : inCorso?.id === id ? inCorso.a : 'attesa'

  return (
    <aside className="ispettore cerca-suoni" aria-label="Cerca suoni su Freesound">
      <div className="ispettore-testa">
        <h2>Cerca suoni</h2>
        <button className="icona" onClick={onChiudi} aria-label="Chiudi la ricerca" title="Chiudi">
          ×
        </button>
      </div>

      {stato && !stato.configurato ? (
        <div className="cerca-avviso">
          <p>Per cercare su Freesound servono le chiavi del tuo account.</p>
          <button onClick={() => vai({ tipo: 'impostazioni' })}>Apri Impostazioni</button>
        </div>
      ) : (
        <>
          <form
            className="cerca-campo"
            onSubmit={(e) => {
              e.preventDefault()
              if (testo.trim()) void carica({ testo: testo.trim() }, 1)
            }}
          >
            <input
              type="search"
              autoFocus
              aria-label="Cosa cerchi"
              placeholder="pioggia, taverna, spada…"
              value={testo}
              onChange={(e) => setTesto(e.target.value)}
            />
            <button type="submit" disabled={cerca || !testo.trim()}>
              {cerca ? 'Cerco…' : 'Cerca'}
            </button>
          </form>
          <div className="filtri-freesound">
            <div className="scelta-tipo" role="radiogroup" aria-label="Tipo di suono">
              {[null, ...TIPI].map((t) => (
                <button
                  key={t ?? 'tutti'}
                  role="radio"
                  aria-checked={filtri.tipo === t}
                  className={filtri.tipo === t ? 'attivo' : ''}
                  onClick={() => filtra({ tipo: t })}
                  title={t === 'loop' ? 'Suoni che si ripetono senza stacco' : t === 'colpo' ? 'Un solo evento' : undefined}
                >
                  {t ? NOME_TIPO[t] : 'Tutti'}
                </button>
              ))}
            </div>
            <select aria-label="Durata" value={filtri.durata} onChange={(e) => filtra({ durata: e.target.value })}>
              {DURATE.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.nome}
                </option>
              ))}
            </select>
            <select
              aria-label="Ordine"
              value={filtri.ordine}
              onChange={(e) => filtra({ ordine: e.target.value as Ordine })}
            >
              {ORDINI.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.nome}
                </option>
              ))}
            </select>
          </div>
          <label className="ispettore-campo">
            Gruppo dei suoni che scegli
            <select value={gruppo} onChange={(e) => setGruppo(e.target.value)}>
              {(gruppi.length ? gruppi : ['Suoni']).map((g) => (
                <option key={g}>{g}</option>
              ))}
            </select>
          </label>
          {stato && !stato.collegato && (
            <p className="spiega">
              Puoi cercare e ascoltare. Per aggiungere serve l'accesso:{' '}
              <button className="link" onClick={() => vai({ tipo: 'impostazioni' })}>
                Impostazioni → Freesound
              </button>
              .
            </p>
          )}
          {cercato && 'testo' in cercato.ricerca && (
            <p className="spiega">
              {totale === 0
                ? `Nessun suono CC0 per «${cercato.ricerca.testo}». Prova in inglese o togli qualche filtro.`
                : `${quanti(totale)} per «${cercato.ricerca.testo}»`}
            </p>
          )}
          {cercato && 'simili' in cercato.ricerca && (
            <p className="spiega">
              {totale === 0 ? 'Nessun suono CC0 simile a ' : `${quanti(totale)} ${totale === 1 ? 'simile' : 'simili'} a `}«{cercato.ricerca.nome}».{' '}
              {testo.trim() && (
                <button className="link" onClick={() => void carica({ testo: testo.trim() }, 1)}>
                  Torna a «{testo.trim()}»
                </button>
              )}
            </p>
          )}
          <ul className="risultati-freesound">
            {risultati.map((r) => (
              <li key={r.id}>
                <button
                  className={`icona ascolta ${ascolto === r.id ? 'attivo' : ''}`}
                  onClick={() => ascolta(r)}
                  aria-label={ascolto === r.id ? `Ferma ${r.nome}` : `Ascolta ${r.nome}`}
                  aria-pressed={ascolto === r.id}
                >
                  {ascolto === r.id ? '❚❚' : '▶'}
                </button>
                <span className="risultato-testo">
                  <span className="nome" title={r.nome}>
                    {r.nome}
                  </span>
                  <span className="sotto">
                    {formatMinutiSecondi(r.durata_s)} di {r.autore}
                    {r.peso_b !== null && ` · ${formatPeso(r.peso_b)}`}
                    {r.tag.length > 0 && ` · ${r.tag.slice(0, 3).join(', ')}`}
                  </span>
                </span>
                {r.forma_onda && <img className="onda-freesound" src={r.forma_onda} alt="" loading="lazy" />}
                <span className="aggiungi-come">
                  {aggiunti.has(r.id) ? (
                    <span className="aggiunto">Aggiunto</span>
                  ) : (
                    <button
                      aria-pressed={!!scelta(r.id)}
                      className={scelta(r.id) ? 'attivo' : ''}
                      disabled={scarico !== null}
                      onClick={() => scegli(r)}
                      title={scelta(r.id) ? 'Togli dalla selezione' : 'Metti nella selezione, si scarica dopo'}
                    >
                      {scelta(r.id) ? 'Scelto' : 'Scegli'}
                    </button>
                  )}
                  <button
                    className="link simili"
                    disabled={cerca}
                    onClick={() => void carica({ simili: r.id, nome: r.nome }, 1)}
                    title="Cerca suoni che somigliano a questo"
                  >
                    Simili
                  </button>
                </span>
              </li>
            ))}
          </ul>
          {altri && cercato && (
            <button disabled={cerca} onClick={() => void carica(cercato.ricerca, cercato.pagina + 1)}>
              Altri risultati
            </button>
          )}
          {selezione.length > 0 && (
            <section className="selezione-freesound" aria-label="Suoni scelti">
              <h3>
                {selezione.length === 1 ? '1 suono scelto' : `${selezione.length} suoni scelti`}
                {peso.byte > 0 && <span className="peso">{`${peso.tutti ? '' : 'almeno '}${formatPeso(peso.byte)}`}</span>}
              </h3>
              <ul>
                {selezione.map((v) => (
                  <li key={v.risultato.id}>
                    <input
                      aria-label={`Nome di ${v.risultato.nome}`}
                      value={v.nome}
                      disabled={scarico !== null}
                      onChange={(e) => cambiaVoce(v.risultato.id, { nome: e.target.value })}
                    />
                    <select
                      aria-label={`Tipo di ${v.nome}`}
                      value={v.tipo}
                      disabled={scarico !== null}
                      onChange={(e) => cambiaVoce(v.risultato.id, { tipo: e.target.value as TipoSuono })}
                    >
                      {TIPI.map((t) => (
                        <option key={t} value={t}>
                          {NOME_TIPO[t]}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label={`Gruppo di ${v.nome}`}
                      value={v.gruppo}
                      disabled={scarico !== null}
                      onChange={(e) => cambiaVoce(v.risultato.id, { gruppo: e.target.value })}
                    >
                      {[...new Set([...(gruppi.length ? gruppi : ['Suoni']), v.gruppo])].map((g) => (
                        <option key={g}>{g}</option>
                      ))}
                    </select>
                    <button
                      className="icona"
                      aria-label={`Togli ${v.nome}`}
                      title="Togli dalla selezione"
                      disabled={scarico !== null}
                      onClick={() => scegli(v.risultato)}
                    >
                      ×
                    </button>
                    {v.errore && <p className="errore-voce">Non scaricato: {v.errore}</p>}
                    {scarico && <StatoVoce aggiunto={aggiunti.has(v.risultato.id)} avanzamento={avanzamentoDi(v.risultato.id)} />}
                  </li>
                ))}
              </ul>
              <button
                className="primario"
                disabled={scarico !== null || !stato?.collegato}
                onClick={() => void aggiungiTutti()}
              >
                {scarico
                  ? `Scarico ${scarico[0]} di ${scarico[1]}…`
                  : selezione.length === 1
                    ? 'Aggiungi 1 suono alla soundboard'
                    : `Aggiungi ${selezione.length} suoni alla soundboard`}
              </button>
            </section>
          )}
        </>
      )}
    </aside>
  )
}

/** Durante lo scaricamento, sotto ogni voce: in coda, quanto è arrivato, o già aggiunto. */
function StatoVoce({ aggiunto, avanzamento }: { aggiunto: boolean; avanzamento: Avanzamento | 'attesa' | null }) {
  if (aggiunto) return <p className="stato-voce aggiunto">Aggiunto alla soundboard</p>
  if (avanzamento === null) return <p className="stato-voce">In coda</p>
  if (avanzamento === 'attesa') {
    return (
      <p className="stato-voce scarica">
        <progress aria-label="Scaricamento" />
        Chiedo l'originale a Freesound…
      </p>
    )
  }
  return (
    <p className="stato-voce scarica">
      <progress
        aria-label="Scaricamento"
        value={avanzamento.attesi_b ? avanzamento.arrivati_b : undefined}
        max={avanzamento.attesi_b ?? undefined}
      />
      {testoAvanzamento(avanzamento)}
    </p>
  )
}
