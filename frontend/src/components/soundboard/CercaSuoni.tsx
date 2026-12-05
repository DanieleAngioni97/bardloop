import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { api, type RisultatoFreesound, type StatoFreesound } from '../../api'
import { useComandi } from '../../comandi'
import { registraChiusuraEsc } from '../../lib/chiusuraEsc'
import { NOME_TIPO, type TipoSuono, type Variante } from '../../lib/soundboard'
import {
  conAvanzamento,
  DURATE,
  FILTRI_VUOTI,
  formatDurataSuono,
  ORDINI,
  spostaSelezione,
  tipoPrevisto,
  voceSelezione,
  type Avanzamento,
  type FiltriFreesound,
  type Ordine,
  type VoceSelezione,
} from '../../lib/freesound'
import { SchedaSuono } from './SchedaSuono'

const TIPI: TipoSuono[] = ['loop', 'colpo', 'sparso']

const quanti = (n: number) => (n === 1 ? '1 suono CC0' : `${n.toLocaleString('it-IT')} suoni CC0`)

/** Cosa mostra la lista: i risultati di un testo cercato o i suoni simili a uno. */
type Ricerca = { testo: string } | { simili: number; nome: string }

type Props = {
  gruppi: string[]
  onAggiungi: (v: Variante, voce: VoceSelezione) => void
  onChiudi: () => void
  /** il nome della soundboard, per il sottotitolo */
  nomeSoundboard?: string
  /** il gruppo dove arrivano i suoni all'apertura; se manca, il primo */
  gruppoIniziale?: string
}

/** Il pannello sta sopra il contenuto, tra la barra laterale e il lettore; fuori dall'app resta dov'è. */
const contenitore = () => (typeof document === 'undefined' ? null : (document.querySelector('.contenuto')?.parentElement ?? null))

/**
 * Cerca suoni CC0 su Freesound a tutta finestra: a sinistra filtri e risultati, a destra la scheda
 * del suono scelto. L'anteprima suona nella finestra dell'app (`Audio`, non il motore: Pd non legge
 * un audio in streaming), un suono alla volta; «Aggiungi» scarica l'originale e lo porta nel gruppo
 * di arrivo della soundboard aperta.
 */
export function CercaSuoni({ gruppi, onAggiungi, onChiudi, nomeSoundboard, gruppoIniziale }: Props) {
  const { vai, avviso } = useComandi()
  const [stato, setStato] = useState<StatoFreesound | null>(null)
  const [testo, setTesto] = useState('')
  const [filtri, setFiltri] = useState<FiltriFreesound>(FILTRI_VUOTI)
  const [cercato, setCercato] = useState<{ ricerca: Ricerca; pagina: number } | null>(null)
  const [risultati, setRisultati] = useState<RisultatoFreesound[]>([])
  const [totale, setTotale] = useState(0)
  const [altri, setAltri] = useState(false)
  const [cerca, setCerca] = useState(false)
  const elenco = gruppi.length ? gruppi : ['Suoni']
  const [gruppo, setGruppo] = useState(gruppoIniziale && elenco.includes(gruppoIniziale) ? gruppoIniziale : elenco[0])
  const [scelto, setScelto] = useState(0)
  const [ascolto, setAscolto] = useState<number | null>(null)
  // il suono che si sta scaricando e quanto è arrivato dell'originale
  const [scarico, setScarico] = useState<number | null>(null)
  const [inCorso, setInCorso] = useState<{ id: number; a: Avanzamento } | null>(null)
  const [aggiunti, setAggiunti] = useState<Set<number>>(new Set())
  const [errori, setErrori] = useState<Record<number, string>>({})
  const [radice] = useState(contenitore)
  const audio = useRef<HTMLAudioElement | null>(null)
  const righe = useRef(new Map<number, HTMLLIElement>())
  const chiudi = useRef(onChiudi)

  useEffect(() => {
    api.freesound().then(setStato).catch((e: Error) => avviso(e.message))
  }, [avviso])

  useEffect(() => {
    chiudi.current = onChiudi
  })

  // Esc chiude il pannello senza sfumare i suoni; chiudendolo l'anteprima si ferma
  useEffect(() => {
    const toglie = registraChiusuraEsc(() => chiudi.current())
    return () => {
      toglie()
      audio.current?.pause()
    }
  }, [])

  // la pagina sotto non prende il fuoco con Tab mentre la ricerca è aperta
  useEffect(() => {
    if (!radice) return
    const sotto = radice.querySelector<HTMLElement>('.contenuto')
    if (!sotto) return
    sotto.inert = true
    return () => {
      sotto.inert = false
    }
  }, [radice])

  const corrente = risultati[Math.min(scelto, risultati.length - 1)] as RisultatoFreesound | undefined
  const occupato = scarico !== null

  const ferma = useCallback(() => {
    audio.current?.pause()
    setAscolto(null)
  }, [])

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
      if (pagina === 1) {
        ferma()
        setScelto(0)
      }
    } catch (e) {
      avviso((e as Error).message)
    } finally {
      setCerca(false)
    }
  }

  const ascolta = (r: RisultatoFreesound) => {
    const lettore = (audio.current ??= new Audio())
    if (ascolto === r.id) {
      ferma()
      return
    }
    lettore.src = r.anteprima
    lettore.onended = () => setAscolto(null)
    lettore.play().catch((e: Error) => {
      // un'anteprima che ne scavalca un'altra interrompe la prima: non è un errore
      if (e.name === 'AbortError') return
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

  const vaiA = (i: number) => {
    if (i !== scelto) ferma()
    setScelto(i)
    righe.current.get(risultati[i]?.id)?.focus()
  }

  const aggiungi = async (r: RisultatoFreesound) => {
    if (aggiunti.has(r.id) || occupato || !stato?.collegato) return
    const voce = voceSelezione(r, filtri.tipo, gruppo)
    setScarico(r.id)
    setErrori(({ [r.id]: _tolto, ...resto }) => resto)
    try {
      const scarica = conAvanzamento(api.scaricaFreesound, api.scaricamentoFreesound, (id, a) =>
        setInCorso(a ? { id, a } : null),
      )
      const { anteprima, ...variante } = await scarica(r.id)
      onAggiungi(variante, voce)
      setAggiunti((prima) => new Set(prima).add(r.id))
      avviso(
        anteprima
          ? `${voce.nome}: l'originale è in un formato che il motore non legge, aggiunta l'anteprima mp3`
          : `Aggiunto «${voce.nome}» in «${voce.gruppo}» come ${NOME_TIPO[voce.tipo]}`,
      )
    } catch (e) {
      setErrori((prima) => ({ ...prima, [r.id]: (e as Error).message }))
      avviso(`Non scaricato «${voce.nome}»: ${(e as Error).message}`)
    } finally {
      setScarico(null)
      setInCorso(null)
    }
  }

  // frecce e Home/End scorrono i risultati; Spazio ascolta e Invio aggiunge quando il fuoco è sulla riga
  const tastiLista = (e: KeyboardEvent<HTMLUListElement>) => {
    if (!risultati.length) return
    if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) {
      e.preventDefault()
      vaiA(spostaSelezione(scelto, risultati.length, e.key))
      return
    }
    // su un pulsante della riga Spazio e Invio fanno ciò che dice il pulsante
    if ((e.target as HTMLElement).tagName === 'BUTTON' || !corrente) return
    if (e.key === ' ') {
      e.preventDefault()
      ascolta(corrente)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      void aggiungi(corrente)
    }
  }

  const avanzamentoDi = (id: number): Avanzamento | 'attesa' | null =>
    id !== scarico ? null : inCorso?.id === id ? inCorso.a : 'attesa'

  const statoDi = (id: number) => (aggiunti.has(id) ? 'aggiunto' : id === scarico ? 'scarica' : 'libero')

  const pannello = (
    <aside className="cerca-suoni" aria-label="Cerca suoni su Freesound">
      <header className="ric-testa">
        <h2>
          Cerca suoni
          <small>{nomeSoundboard ? `Suoni CC0 da Freesound, per «${nomeSoundboard}»` : 'Suoni CC0 da Freesound'}</small>
        </h2>
        <label className="arrivo-gruppo">
          I suoni arrivano in
          <select value={gruppo} onChange={(e) => setGruppo(e.target.value)}>
            {[...new Set([...elenco, gruppo])].map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
        </label>
        <button className="primario" onClick={onChiudi}>
          {aggiunti.size ? `Fine, torna alla soundboard (${aggiunti.size})` : 'Torna alla soundboard'}
        </button>
      </header>

      {stato && !stato.configurato ? (
        <div className="cerca-avviso">
          <p>Per cercare su Freesound servono le chiavi del tuo account.</p>
          <button onClick={() => vai({ tipo: 'impostazioni' })}>Apri Impostazioni</button>
        </div>
      ) : (
        <>
          <div className="ric-filtri">
            <form
              className="campo-cerca"
              onSubmit={(e) => {
                e.preventDefault()
                if (testo.trim()) void carica({ testo: testo.trim() }, 1)
              }}
            >
              <svg viewBox="0 0 16 16" aria-hidden="true">
                <circle cx="7" cy="7" r="4.5" />
                <path d="m10.5 10.5 3.5 3.5" />
              </svg>
              <input
                type="search"
                autoFocus
                aria-label="Cosa cerchi"
                placeholder="pioggia, taverna, spada…"
                enterKeyHint="search"
                value={testo}
                onChange={(e) => setTesto(e.target.value)}
              />
            </form>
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
            <select aria-label="Ordine" value={filtri.ordine} onChange={(e) => filtra({ ordine: e.target.value as Ordine })}>
              {ORDINI.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.nome}
                </option>
              ))}
            </select>
            <span className="conta-risultati" aria-live="polite">
              {cerca ? 'Cerco…' : cercato ? (totale ? quanti(totale) : 'Nessun risultato') : ''}
            </span>
          </div>

          {stato && !stato.collegato && (
            <p className="spiega avviso-accesso">
              Puoi cercare e ascoltare. Per aggiungere serve l'accesso:{' '}
              <button className="link" onClick={() => vai({ tipo: 'impostazioni' })}>
                Impostazioni, Freesound
              </button>
              .
            </p>
          )}

          <div className="ric-corpo">
            <div className="ric-colonna" aria-busy={cerca}>
              {cercato && 'simili' in cercato.ricerca && (
                <p className="spiega simili-a">
                  {totale === 0 ? 'Nessun suono CC0 simile a ' : `${quanti(totale)} ${totale === 1 ? 'simile' : 'simili'} a `}
                  «{cercato.ricerca.nome}».{' '}
                  {testo.trim() && (
                    <button className="link" onClick={() => void carica({ testo: testo.trim() }, 1)}>
                      Torna a «{testo.trim()}»
                    </button>
                  )}
                </p>
              )}
              {!cercato && <p className="vuoto">Scrivi cosa cerchi e premi Invio. Le parole inglesi trovano più suoni.</p>}
              {cercato && risultati.length === 0 && !cerca && (
                <p className="vuoto">
                  {'testo' in cercato.ricerca
                    ? `Nessun suono CC0 per «${cercato.ricerca.testo}». Prova in inglese o togli qualche filtro.`
                    : 'Freesound non ha suoni simili con licenza CC0.'}
                </p>
              )}
              <ul className="risultati" role="listbox" aria-label="Risultati" onKeyDown={tastiLista}>
                {risultati.map((r, i) => {
                  const e = i === Math.min(scelto, risultati.length - 1)
                  const s = statoDi(r.id)
                  return (
                    <li
                      key={r.id}
                      ref={(el) => {
                        if (el) righe.current.set(r.id, el)
                        else righe.current.delete(r.id)
                      }}
                      className={`risultato ${e ? 'scelto' : ''}`}
                      role="option"
                      aria-selected={e}
                      tabIndex={e ? 0 : -1}
                      onClick={() => vaiA(i)}
                    >
                      <button
                        className="ascolta"
                        tabIndex={-1}
                        aria-label={ascolto === r.id ? `Ferma ${r.nome}` : `Ascolta ${r.nome}`}
                        aria-pressed={ascolto === r.id}
                        onClick={(ev) => {
                          ev.stopPropagation()
                          setScelto(i)
                          ascolta(r)
                        }}
                      >
                        <svg viewBox="0 0 12 12" aria-hidden="true">
                          {ascolto === r.id ? <path d="M2.5 1h2.5v10H2.5zM7 1h2.5v10H7z" /> : <path d="M2.5 1v10l8-5z" />}
                        </svg>
                      </button>
                      <span className="risultato-testo">
                        <span className="nome" title={r.nome}>
                          {r.nome}
                        </span>
                        <span className="meta">
                          <span className="tipo">{NOME_TIPO[tipoPrevisto(r, filtri.tipo).tipo]}</span>
                          <span>{formatDurataSuono(r.durata_s)}</span>
                          <span>{r.autore}</span>
                          {r.tag.length > 0 && <span className="tag-riga">{r.tag.slice(0, 3).join(', ')}</span>}
                        </span>
                      </span>
                      {s === 'aggiunto' ? (
                        <span className="aggiunto">Aggiunto</span>
                      ) : (
                        <button
                          className="aggiungi"
                          tabIndex={-1}
                          disabled={s === 'scarica' || occupato || !stato?.collegato}
                          aria-label={`Aggiungi ${r.nome}`}
                          onClick={(ev) => {
                            ev.stopPropagation()
                            void aggiungi(r)
                          }}
                        >
                          {s === 'scarica' ? 'Scarico…' : 'Aggiungi'}
                        </button>
                      )}
                    </li>
                  )
                })}
              </ul>
              {altri && cercato && (
                <button className="altri" disabled={cerca} onClick={() => void carica(cercato.ricerca, cercato.pagina + 1)}>
                  Altri risultati
                </button>
              )}
            </div>

            {corrente ? (
              <SchedaSuono
                key={corrente.id}
                r={corrente}
                gruppo={gruppo}
                previsto={tipoPrevisto(corrente, filtri.tipo)}
                ascolta={ascolto === corrente.id}
                stato={statoDi(corrente.id)}
                avanzamento={avanzamentoDi(corrente.id)}
                errore={errori[corrente.id] ?? null}
                puoAggiungere={!!stato?.collegato}
                occupato={occupato}
                onAscolta={() => ascolta(corrente)}
                onAggiungi={() => void aggiungi(corrente)}
                onSimili={() => void carica({ simili: corrente.id, nome: corrente.nome }, 1)}
              />
            ) : (
              <div className="scheda-vuota">
                <p>Scegli un suono dall'elenco per vederne la forma d'onda, i tag e la descrizione.</p>
              </div>
            )}
          </div>
        </>
      )}
    </aside>
  )

  return radice ? createPortal(pannello, radice) : pannello
}
