import { Fragment, useCallback, useEffect, useMemo, useImperativeHandle, useRef, useState, type Ref } from 'react'
import { api, type Sospetto, type StatoLettore } from '../api'
import { fraseAiuto, SCORCIATOIE_EDITOR, zonaAiuto, type ZonaAiuto } from '../lib/aiuto'
import { annulla, corrente, fai, inizia, ripeti, vaiA as tornaA, type Cronologia } from '../lib/cronologia'
import { comandoEditor, staScrivendo } from '../lib/shortcuts'
import {
  aggancia,
  aggiungiSezione,
  battuteNelTratto,
  cambiaFine,
  conGrigliaProposta,
  conSospettiDelTratto,
  conSalto,
  dissolvenzaDiPartenza,
  derivaSezioni,
  eliminaSezione,
  errori,
  GRIGLIA_INIZIALE,
  grigliaPerIlClic,
  impostaDissolvenzaSezione,
  impostaGiroBrano,
  impostaGiroSezione,
  impostaPre,
  leggiIntero,
  transizioneSezione,
  passoCursore,
  rinomina,
  saltaAlDoppioClic,
  selezioneVicina,
  sezioneCheSuona,
  sospettoVicino,
  saltoNetto,
  spostaSegnaposto,
  type Scheda,
} from '../lib/editor'
import {
  aggiungiMarcatore,
  battutaIn,
  cambiaMarcatore,
  daDueBattute,
  dimezza,
  formatBattute,
  formatMinutiSecondi,
  lunghezzaBattuta,
  marcatoreDi,
  raddoppia,
  spostaBattuta,
  spostaDiBattiti,
  spostaGriglia,
  togliMarcatore,
  unoQui,
  type Griglia,
} from '../lib/tempo'
import { zoomPossibili } from '../lib/vista'
import {
  IconaAggancio,
  IconaAllontana,
  IconaAnalizza,
  IconaAscolta,
  IconaAscoltaCursore,
  IconaAvanzate,
  IconaBattutaAvanti,
  IconaBattutaIndietro,
  IconaMovimentoAvanti,
  IconaMovimentoIndietro,
  IconaRegistro,
  IconaAvvicina,
  IconaChiudi,
  IconaElimina,
  IconaFine,
  IconaNetto,
  IconaNuovaSezione,
  IconaProsegue,
  IconaRipete,
  IconaSalto,
} from './Icone'
import { Metronomo } from './Metronomo'
import { Onda } from './Onda'
import { Waveform } from './Waveform'

const ANALISI = 'Analizzo il brano (qualche secondo)'
const ANALISI_GRIGLIA = 'Cerco la griglia nel brano (qualche secondo)'
const ANALISI_TRATTO = 'Analizzo il tratto (qualche secondo)'

type Props = {
  branoId: string
  stato: StatoLettore
  azione: (nome: string, corpo?: unknown) => void
  avviso: (testo: string) => void
  onSporco: (sporco: boolean) => void
  onChiudi: () => void
  /** I tasti dell'editor, letti dall'App prima delle scorciatoie del lettore */
  tasti: Ref<TastiEditor>
  /** Il salvataggio, per chi deve salvare la scheda prima di riavviare l'app; vero se non c'è più niente da salvare */
  salvataggio?: Ref<SalvaScheda>
}

export type TastiEditor = (e: KeyboardEvent) => boolean
export type SalvaScheda = () => Promise<boolean>

const ZOOM = [2, 5, 10, 20, 40, 80]
// come MIN_TAIL_S nel backend: una coda più corta non diventa la sezione END
const CODA_MINIMA_S = 0.1

const secondi = (t: number) => t.toFixed(3)

export function SheetEditor({ branoId, stato, azione, avviso, onSporco, onChiudi, tasti, salvataggio }: Props) {
  const [originale, setOriginale] = useState<Scheda | null>(null)
  const [nuova, setNuova] = useState(false)
  // ogni modifica della bozza passa dalla cronologia: annulla, ripeti e registro (Q11, Q22)
  const [cronologia, setCronologia] = useState<Cronologia<Scheda> | null>(null)
  const bozza = cronologia ? corrente(cronologia) : null
  // un gesto = un clic, un trascinamento o un campo dal focus all'uscita: le sue modifiche
  // diventano una voce sola della cronologia
  const gestoN = useRef(0)
  const gesto = (tipo: string) => `${tipo}-${gestoN.current}`
  const modifica = useCallback((cambia: (b: Scheda) => Scheda, etichetta: string, gesto: string | null = null) => {
    setCronologia((c) => (c ? fai(c, cambia(corrente(c)), etichetta, gesto) : c))
  }, [])
  const [onda, setOnda] = useState<{ punti_al_secondo: number; picchi: number[] } | null>(null)
  const [zoom, setZoom] = useState(2)
  const [vaiA, setVaiA] = useState<{ t: number; n: number } | null>(null)
  const [agganciaAttivo, setAgganciaAttivo] = useState(true)
  const [grigliaProposta, setGrigliaProposta] = useState(false)
  // la griglia spenta per ultima: riaccendendo torna com'era, correzioni comprese
  const grigliaSpenta = useRef<Griglia | null>(null)
  const [cursore, setCursore] = useState(0)
  // trascinando la striscia delle battute: la griglia di partenza più lo spostamento
  const grigliaPresa = useRef<Griglia | null>(null)
  const [selezionata, setSelezionata] = useState<number | 'fine' | null>(null)
  // il marcatore di tempo scelto con un clic sul suo rombo; null = quello al cursore
  const [marcatoreScelto, setMarcatoreScelto] = useState<number | null>(null)
  // il tratto selezionato trascinando su un punto vuoto dell'onda, come in Reaper
  const [tratto, setTratto] = useState<{ da: number; a: number } | null>(null)
  const [battuteTratto, setBattuteTratto] = useState<number | null>(null)
  // i punti da controllare a orecchio, dall'ultima analisi
  const [sospetti, setSospetti] = useState<Sospetto[]>([])
  const [rinominando, setRinominando] = useState<number | null>(null)
  const [zona, setZona] = useState<ZonaAiuto | null>(null)
  // pannelli chiusi di default: l'editor resta pulito (Q22)
  const [pannello, setPannello] = useState<'aiuto' | 'registro' | null>(null)
  const daAscoltare = useRef<number | null>(null)
  const [lavoro, setLavoro] = useState<string | null>(null)
  // la dissolvenza del salto prima di passare a «netto»: tornando indietro riprende quella
  const ultimoSalto = useRef(1000)
  // le righe con il pannello «avanzate» aperto, per posizione: chiuso di default (Q22, Q23)
  const [apertura, setApertura] = useState<{ sezioni: number | undefined; righe: ReadonlySet<number> }>({
    sezioni: undefined,
    righe: new Set(),
  })
  // aggiungere o togliere una sezione sposta le posizioni: si richiude tutto invece di aprire la riga sbagliata
  const avanzate = apertura.sezioni === bozza?.sezioni.length ? apertura.righe : new Set<number>()

  useEffect(() => {
    let attivo = true
    Promise.all([api.scheda(branoId), api.formaOnda(branoId)])
      .then(async ([scheda, picchi]) => {
        const base = scheda ?? (await api.nuovaScheda(branoId))
        if (!attivo) return
        setOriginale(base)
        setCronologia(inizia(base))
        setNuova(scheda === null)
        setOnda(picchi)
      })
      .catch((e: Error) => avviso(e.message))
    return () => {
      attivo = false
    }
  }, [branoId, avviso])

  const sporco = useMemo(
    () => nuova || JSON.stringify(bozza) !== JSON.stringify(originale),
    [nuova, bozza, originale],
  )
  useEffect(() => onSporco(sporco), [sporco, onSporco])

  // dal pulsante e da Cmd/Ctrl+S; con errori nella scheda li dice e non salva
  const salva = useCallback(async (): Promise<boolean> => {
    if (!bozza || !sporco) return true
    if (lavoro !== null) return false
    const problemi = errori(bozza)
    if (problemi.length) {
      avviso(`Non salvata: ${problemi.join(' ')}`)
      return false
    }
    setLavoro('Salvo…')
    try {
      const salvata = await api.salvaScheda(branoId, bozza)
      setOriginale(salvata)
      // il server può normalizzare la scheda: si annota solo se è cambiata davvero
      setCronologia((c) => (c && JSON.stringify(corrente(c)) !== JSON.stringify(salvata) ? fai(c, salvata, 'Scheda salvata') : c))
      setNuova(false)
      avviso('Scheda salvata')
      return true
    } catch (e) {
      avviso(`Non salvata: ${(e as Error).message}`)
      return false
    } finally {
      setLavoro(null)
    }
  }, [bozza, sporco, lavoro, branoId, avviso])
  useImperativeHandle(salvataggio, () => salva, [salva])

  const vaiAlSospetto = useCallback(
    (x: Sospetto) => {
      setCursore(x.inizio_s)
      setMarcatoreScelto(null)
      setVaiA((v) => ({ t: x.inizio_s, n: (v?.n ?? 0) + 1 }))
      avviso(x.nota)
    },
    [avviso],
  )

  // App chiama questa funzione prima delle scorciatoie del lettore: un tasto preso qui non va oltre
  useImperativeHandle(
    tasti,
    () => (e: KeyboardEvent) => {
      const bersaglio = e.target as HTMLElement
      const comando = comandoEditor({
        key: e.key,
        scrivendo: staScrivendo({
          tag: bersaglio.tagName ?? '',
          type: (bersaglio as HTMLInputElement).type ?? '',
          editable: bersaglio.isContentEditable ?? false,
        }),
        ctrl: e.ctrlKey,
        meta: e.metaKey,
        alt: e.altKey,
        shift: e.shiftKey,
      })
      if (comando === null) return false
      if (comando === 'annulla') setCronologia((c) => (c ? annulla(c) : c))
      else if (comando === 'ripeti') setCronologia((c) => (c ? ripeti(c) : c))
      else if (comando === 'salva') void salva()
      else if (comando === 'aiuto') setPannello((p) => (p === 'aiuto' ? null : 'aiuto'))
      else if (!bozza) return false
      else if (comando === 'nuova-sezione') {
        const nuova = aggiungiSezione(bozza, cursore)
        if (nuova === bozza) avviso('Qui non può iniziare una sezione: sposta il cursore')
        else {
          modifica(() => nuova, 'Nuova sezione')
          setSelezionata(nuova.sezioni.findIndex((s) => s.inizio_s === cursore))
        }
      } else if (comando === 'elimina-sezione') {
        if (typeof selezionata !== 'number' || bozza.sezioni.length <= 1) return false
        modifica((b) => eliminaSezione(b, selezionata), `Eliminata ${bozza.sezioni[selezionata].nome}`)
        setSelezionata(Math.max(0, selezionata - 1))
      } else if (comando === 'rinomina-sezione') {
        if (typeof selezionata !== 'number') return false
        setRinominando(selezionata)
      } else if (comando === 'sospetto-dopo' || comando === 'sospetto-prima') {
        const vicino = sospettoVicino(sospetti, cursore, comando === 'sospetto-dopo' ? 1 : -1)
        if (!vicino) {
          avviso(sospetti.length ? 'Nessun altro punto da controllare da questa parte' : 'Nessun punto da controllare: prima analizza')
          return true
        }
        vaiAlSospetto(vicino)
      } else if (comando === 'sezione-prima' || comando === 'sezione-dopo') {
        const vicina = selezioneVicina(selezionata, bozza.sezioni.length, comando === 'sezione-dopo' ? 1 : -1)
        setSelezionata(vicina)
        const t = vicina === 'fine' ? bozza.fine_s : bozza.sezioni[vicina].inizio_s
        setVaiA((v) => ({ t, n: (v?.n ?? 0) + 1 }))
      } else {
        const direzione = comando === 'cursore-avanti' || comando === 'battito-avanti' ? 1 : -1
        const unita = comando === 'battito-avanti' || comando === 'battito-indietro' ? 'battito' : 'battuta'
        setCursore(passoCursore(cursore, bozza.griglia, direzione, unita, bozza.durata_s))
      }
      return true
    },
    [salva, bozza, cursore, selezionata, modifica, avviso, sospetti, vaiAlSospetto],
  )

  // il clic segue la griglia della bozza mentre la si corregge; chiudendo torna quella salvata
  const chiaveGriglia = JSON.stringify(bozza?.griglia ?? null)
  const sulBrano = stato.brano?.id === branoId && stato.trasporto !== 'caricamento'
  useEffect(() => {
    if (!sulBrano) return
    const griglia = grigliaPerIlClic(JSON.parse(chiaveGriglia) as Griglia | null)
    if (griglia === undefined) return
    api.azione('griglia-prova', { id: branoId, griglia }).catch((e: Error) => avviso(e.message))
  }, [chiaveGriglia, sulBrano, branoId, avviso])
  const grigliaSalvata = useRef<Griglia | null>(null)
  useEffect(() => {
    grigliaSalvata.current = nuova ? null : (originale?.griglia ?? null)
  }, [nuova, originale])
  useEffect(
    () => () => {
      api
        .azione('griglia-prova', { id: branoId, griglia: grigliaSalvata.current })
        .catch((e: Error) => avviso(e.message))
    },
    [branoId, avviso],
  )

  // R5.4: il lettore va sul brano, poi alla posizione da ascoltare
  useEffect(() => {
    if (daAscoltare.current === null) return
    if (stato.brano?.id === branoId && stato.trasporto === 'suona') {
      azione('posizione', { secondi: daAscoltare.current })
      daAscoltare.current = null
    }
  }, [stato.brano?.id, stato.trasporto, branoId, azione])

  if (!cronologia || !bozza || !onda || !originale) {
    return (
      <section className="vista attesa-centrata">
        <Onda etichetta="Carico la scheda" grande />
      </section>
    )
  }

  const problemi = errori(bozza)
  const derivate = derivaSezioni(bozza)
  const g = bozza.griglia
  const livelli = zoomPossibili(bozza.durata_s, ZOOM, window.devicePixelRatio || 1)
  const livello = Math.min(zoom, livelli.length - 1)
  const pixel = livelli[livello]
  const testina = stato.brano?.id === branoId ? stato.posizione_s : null
  // due evidenziazioni (Q14): la sezione che suona e quella su cui si lavora
  const suona = sezioneCheSuona(stato, branoId, bozza)
  const classiRiga = (i: number | 'fine') =>
    [selezionata === i ? 'scelta' : '', suona === i ? 'suona' : ''].filter(Boolean).join(' ')

  // in plain, così suona la bozza come si vede, senza i loop della scheda salvata
  const ascolta = async (t: number) => {
    const da = Math.max(0, t)
    setVaiA((v) => ({ t: da, n: (v?.n ?? 0) + 1 }))
    try {
      if (stato.modalita === 'adaptive') await api.azione('modalita', { modalita: 'plain' })
      if (stato.brano?.id === branoId && stato.trasporto !== 'caricamento') {
        await api.azione('posizione', { secondi: da })
        if (stato.trasporto !== 'suona') await api.azione('play')
      } else {
        await api.azione('suona-brano', { id: branoId })
        daAscoltare.current = da
      }
    } catch (e) {
      avviso((e as Error).message)
    }
  }

  const doppioClic = async (t: number, libero: boolean) => {
    const punto = aggancia(t, g, agganciaAttivo && !libero)
    setCursore(punto)
    if (!saltaAlDoppioClic(stato, branoId)) return
    try {
      await api.azione('posizione', { secondi: punto })
    } catch (e) {
      avviso((e as Error).message)
    }
  }

  const analizza = async () => {
    setLavoro(ANALISI)
    try {
      const { scheda: analisi, sospetti: trovati } = await api.analizza(branoId)
      modifica(() => analisi, 'Analisi del brano')
      setSospetti(trovati)
      setGrigliaProposta(analisi.griglia !== null)
      avviso('Bozza dell\'analisi pronta: ascoltala, correggila e salva')
    } catch (e) {
      avviso(`Analisi non riuscita: ${(e as Error).message}`)
    } finally {
      setLavoro(null)
    }
  }

  const nomeDi = (i: number | 'fine') => (i === 'fine' ? 'END' : bozza.sezioni[i].nome)
  const sposta = (i: number | 'fine', t: number, libero: boolean) =>
    modifica(
      (b) => spostaSegnaposto(b, i, aggancia(t, b.griglia, agganciaAttivo && !libero)),
      `Spostato l'inizio di ${nomeDi(i)}`,
      gesto('sposta'),
    )
  const pre = (i: number, t: number, libero: boolean) =>
    modifica((b) => impostaPre(b, i, aggancia(t, b.griglia, agganciaAttivo && !libero)), `Pre-sezione di ${nomeDi(i)}`, gesto('pre'))
  const setGriglia = (griglia: Griglia, etichetta: string, gestoGriglia: string | null = null) =>
    modifica((b) => ({ ...b, griglia }), etichetta, gestoGriglia)
  const nomeTratto = (t: { da: number; a: number }) => `${formatMinutiSecondi(t.da)}–${formatMinutiSecondi(t.a)}`
  const analizzaTratto = async (t: { da: number; a: number }) => {
    if (!bozza?.griglia) return
    setLavoro(ANALISI_TRATTO)
    try {
      const richiestaTratto = { griglia: bozza.griglia, da_s: t.da, a_s: t.a, sezioni: bozza.sezioni }
      const { scheda: analisi, sospetti: trovati } = await api.analizza(branoId, richiestaTratto)
      if (analisi.griglia) setGriglia(analisi.griglia, `Analisi del tratto ${nomeTratto(t)}`)
      setSospetti((vecchi) => conSospettiDelTratto(vecchi, trovati, t.da, t.a))
      setGrigliaProposta(true)
    } catch (e) {
      avviso(`Analisi del tratto non riuscita: ${(e as Error).message}`)
    } finally {
      setLavoro(null)
    }
  }

  const cambiaPrimoUno = (valore: number) => {
    modifica((b) => ({ ...b, griglia: { ...(b.griglia ?? GRIGLIA_INIZIALE), prima_battuta_s: valore } }), 'Primo uno', gesto('prima_battuta_s'))
    setGrigliaProposta(false)
  }
  // il marcatore che il pannello mostra: quello scelto sulla striscia, se c'è ancora, o quello al cursore
  const marcatore = g ? (g.marcatori.find((m) => m.battuta === marcatoreScelto) ?? marcatoreDi(g, battutaIn(g, cursore))) : null
  const ultimoMarcatore = g !== null && marcatore !== null && marcatore === g.marcatori[g.marcatori.length - 1]
  const cambiaMarcatoreScelto = (campi: Parameters<typeof cambiaMarcatore>[2], etichetta: string, campo: string | null) => {
    if (!marcatore) return
    const n = marcatore.battuta
    modifica((b) => (b.griglia ? { ...b, griglia: cambiaMarcatore(b.griglia, n, campi) } : b), `${etichetta}, battuta ${n}`, campo && gesto(`${campo}-${n}`))
    setGrigliaProposta(false)
  }

  // accendere la griglia la fa proporre all'analisi: una griglia inventata sembrerebbe giusta
  const accendiGriglia = async (accesa: boolean) => {
    setAgganciaAttivo(false)
    setGrigliaProposta(false)
    if (!accesa) {
      grigliaSpenta.current = g
      modifica((b) => ({ ...b, griglia: null }), 'Griglia spenta')
      return
    }
    if (grigliaSpenta.current) {
      const riaccesa = grigliaSpenta.current
      modifica((b) => ({ ...b, griglia: riaccesa }), 'Griglia accesa')
      return
    }
    setLavoro(ANALISI_GRIGLIA)
    try {
      const { scheda: analisi, sospetti: trovati } = await api.analizza(branoId)
      modifica((b) => conGrigliaProposta(b, analisi), 'Griglia proposta dall\'analisi')
      setSospetti(trovati)
      setGrigliaProposta(analisi.griglia !== null)
    } catch (e) {
      modifica((b) => ({ ...b, griglia: GRIGLIA_INIZIALE }), 'Griglia accesa')
      avviso(`Analisi non riuscita, griglia da regolare a mano: ${(e as Error).message}`)
    } finally {
      setLavoro(null)
    }
  }

  const fineDissolvenza = (campo: 'salto' | 'loop', valore: number) =>
    modifica(
      (b) => ({ ...b, dissolvenze_ms: { ...b.dissolvenze_ms, [campo]: valore } }),
      campo === 'salto' ? 'Dissolvenza del cambio di sezione' : 'Dissolvenza del loop',
      gesto(`dissolvenza-${campo}`),
    )
  const giroBrano = bozza.giro_battute ?? 1
  const nuovoGiroBrano = (testo: string) => {
    const n = leggiIntero(testo, 1)
    if (n !== null) modifica((b) => impostaGiroBrano(b, n), 'Giro del brano', gesto('giro-brano'))
  }
  const apriAvanzate = (i: number) => {
    const righe = new Set(avanzate)
    if (!righe.delete(i)) righe.add(i)
    setApertura({ sezioni: bozza.sezioni.length, righe })
  }
  const coda = bozza.durata_s - bozza.fine_s >= CODA_MINIMA_S
  const netto = saltoNetto(bozza.dissolvenze_ms.salto)

  return (
    <section
      className="vista editor"
      onPointerDownCapture={() => (gestoN.current += 1)}
      onFocusCapture={() => (gestoN.current += 1)}
      onPointerOver={(e) => setZona(zonaAiuto((e.target as HTMLElement).closest<HTMLElement>('[data-aiuto]')?.dataset.aiuto))}
      onPointerLeave={() => setZona(null)}
    >
      <header className="vista-testa">
        <div className="editor-titolo">
          <h1>{bozza.titolo}</h1>
          <p className="artista">
            {nuova ? 'Nuova scheda, non ancora salvata' : 'Scheda adaptive'}
            {sporco && !nuova && (
              <span className="non-salvata" title="Ci sono modifiche non salvate: Cmd/Ctrl+S per salvarle">
                non salvata
              </span>
            )}
          </p>
        </div>
        <button
          className={lavoro === ANALISI ? 'in-analisi' : 'con-icona'}
          onClick={analizza}
          disabled={lavoro !== null}
          title="Propone griglia e sezioni dall'audio"
        >
          {lavoro === ANALISI ? (
            <Onda etichetta={ANALISI} />
          ) : (
            <>
              <IconaAnalizza /> Analizza
            </>
          )}
        </button>
        <button
          onClick={() => {
            modifica(() => originale, 'Annullate le modifiche')
            if (nuova) onChiudi()
          }}
          disabled={!sporco || lavoro !== null}
          title="Torna alla scheda salvata; Cmd/Ctrl+Z la riporta indietro"
        >
          Annulla modifiche
        </button>
        <button
          className="primario"
          onClick={salva}
          disabled={!sporco || problemi.length > 0 || lavoro !== null}
          title="Salva la scheda (Cmd/Ctrl+S)"
        >
          Salva
        </button>
        <button
          className="icona"
          aria-pressed={pannello === 'registro'}
          aria-label="Registro delle modifiche"
          title="Registro delle modifiche: torna a un punto qualsiasi"
          onClick={() => setPannello(pannello === 'registro' ? null : 'registro')}
        >
          <IconaRegistro />
        </button>
        <button
          className="icona aiuto"
          aria-pressed={pannello === 'aiuto'}
          aria-label="Scorciatoie dell'editor"
          title="Scorciatoie dell'editor (?)"
          onClick={() => setPannello(pannello === 'aiuto' ? null : 'aiuto')}
        >
          ?
        </button>
        <button className="icona" onClick={onChiudi} aria-label="Chiudi" title="Chiudi la scheda">
          <IconaChiudi />
        </button>
        {pannello === 'registro' && (
          <div className="pannello-editor" role="dialog" aria-label="Registro delle modifiche" data-aiuto="registro">
            <ol className="registro">
              {cronologia.voci.map((v, i) => (
                <li key={i}>
                  <button
                    className={i === cronologia.indice ? 'attuale' : i > cronologia.indice ? 'annullata' : ''}
                    aria-current={i === cronologia.indice ? 'step' : undefined}
                    onClick={() => setCronologia((c) => (c ? tornaA(c, i) : c))}
                  >
                    {v.etichetta}
                  </button>
                </li>
              ))}
            </ol>
          </div>
        )}
        {pannello === 'aiuto' && (
          <div className="pannello-editor" role="dialog" aria-label="Scorciatoie dell'editor">
            <table className="scorciatoie-editor">
              <tbody>
                {SCORCIATOIE_EDITOR.map((v) => (
                  <tr key={`${v.comando}-${v.descrizione}`}>
                    <th scope="row">{v.comando}</th>
                    <td>{v.descrizione}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </header>

      {problemi.length > 0 && (
        <p className="errori-scheda" role="alert">
          {problemi.join(' ')}
        </p>
      )}
      {lavoro && lavoro !== ANALISI && (
        <p className="lavoro">
          <Onda etichetta={lavoro} /> {lavoro}
        </p>
      )}

      <div className="comandi-editor">
        <div className="gruppo" role="group" aria-label="Griglia delle battute" data-aiuto="griglia">
          <label className="interruttore">
            <input
              type="checkbox"
              checked={g !== null || lavoro === ANALISI_GRIGLIA}
              disabled={lavoro !== null}
              onChange={(e) => accendiGriglia(e.target.checked)}
            />
            Griglia
          </label>
          {g && (
            <>
              <label className="campo" title="Dove cade il primo «uno» del brano">
                <input
                  type="number"
                  step="0.001"
                  min="0"
                  value={g.prima_battuta_s}
                  aria-label="prima battuta (s)"
                  onChange={(e) => cambiaPrimoUno(Number(e.target.value))}
                />
                <span>s al primo uno</span>
              </label>
              <span className="sposta-griglia" role="group" aria-label="Sposta la griglia">
                <button
                  className="icona"
                  aria-label="−1 battuta"
                  title="Griglia indietro di una battuta"
                  onClick={() => setGriglia(spostaDiBattiti(g, -g.marcatori[0].battiti), 'Griglia indietro di una battuta')}
                >
                  <IconaBattutaIndietro />
                </button>
                <button
                  className="icona"
                  aria-label="−1 movimento"
                  title="Griglia indietro di un movimento"
                  onClick={() => setGriglia(spostaDiBattiti(g, -1), 'Griglia indietro di un movimento')}
                >
                  <IconaMovimentoIndietro />
                </button>
                <button
                  className="icona"
                  aria-label="+1 movimento"
                  title="Griglia avanti di un movimento: per un brano in levare"
                  onClick={() => setGriglia(spostaDiBattiti(g, 1), 'Griglia avanti di un movimento')}
                >
                  <IconaMovimentoAvanti />
                </button>
                <button
                  className="icona"
                  aria-label="+1 battuta"
                  title="Griglia avanti di una battuta"
                  onClick={() => setGriglia(spostaDiBattiti(g, g.marcatori[0].battiti), 'Griglia avanti di una battuta')}
                >
                  <IconaBattutaAvanti />
                </button>
                <button
                  title="Il battito più vicino alla testina (o al cursore, da fermo) diventa il primo della battuta"
                  onClick={() => setGriglia(unoQui(g, testina !== null && stato.trasporto === 'suona' ? testina : cursore), 'L\'uno è qui')}
                >
                  L'uno è qui
                </button>
                <button
                  title="Tempo doppio, stessi battiti: le battute si dimezzano (l'analisi ha preso il battito a metà velocità)"
                  onClick={() => setGriglia(raddoppia(g), 'Tempo ×2')}
                >
                  ×2
                </button>
                <button
                  title="Metà tempo, stessi battiti: le battute raddoppiano"
                  onClick={() => setGriglia(dimezza(g), 'Tempo ÷2')}
                >
                  ÷2
                </button>
              </span>
              <button
                className="icona"
                aria-pressed={agganciaAttivo}
                aria-label="aggancio alle battute"
                title="Aggancio alle battute (tieni premuto Maiuscolo mentre trascini per sospenderlo)"
                onClick={() => setAgganciaAttivo(!agganciaAttivo)}
              >
                <IconaAggancio />
              </button>
              <Metronomo clic={stato.clic} onCambia={(corpo) => azione('clic', corpo)} />
            </>
          )}
        </div>

        {g && marcatore && (
          <div className="gruppo marcatore-tempo" role="group" aria-label="Marcatore di tempo" data-aiuto="marcatore">
            <span className="etichetta-marcatore" title={marcatoreScelto === null ? 'Il marcatore in vigore al cursore; clic su un rombo per sceglierne un altro' : 'Il marcatore scelto sulla striscia delle battute'}>
              Dalla battuta {marcatore.battuta}
            </span>
            <label className="campo">
              <input
                type="number"
                step="0.001"
                min="1"
                value={Math.round(marcatore.bpm * 1000) / 1000}
                aria-label="BPM"
                onChange={(e) => cambiaMarcatoreScelto({ bpm: Number(e.target.value) }, 'BPM', 'bpm')}
              />
              <span>BPM</span>
            </label>
            <label className="campo stretto">
              <input
                type="number"
                min="1"
                max="16"
                value={marcatore.battiti}
                aria-label="battiti per battuta"
                onChange={(e) => cambiaMarcatoreScelto({ battiti: Number(e.target.value) }, 'Battiti per battuta', 'battiti')}
              />
              <span>/ battuta</span>
            </label>
            <label className="interruttore" title={ultimoMarcatore ? 'Serve un marcatore dopo: il tempo va per gradi fino a lui' : 'Il tempo va per gradi fino al BPM del marcatore dopo, come in Reaper'}>
              <input
                type="checkbox"
                checked={marcatore.graduale && !ultimoMarcatore}
                disabled={ultimoMarcatore}
                onChange={(e) => cambiaMarcatoreScelto({ graduale: e.target.checked }, e.target.checked ? 'Tempo graduale' : 'Tempo fisso', null)}
              />
              graduale
            </label>
            <button
              disabled={marcatore.battuta === 0}
              title={marcatore.battuta === 0 ? 'Il primo marcatore resta: dà il tempo dall\'inizio' : 'Toglie il marcatore: continua il tempo di quello prima (anche doppio clic sul rombo)'}
              onClick={() => {
                setGriglia(togliMarcatore(g, marcatore.battuta), `Tolto il marcatore della battuta ${marcatore.battuta}`)
                setMarcatoreScelto(null)
              }}
            >
              Togli
            </button>
            <button
              title="Nuovo marcatore sulla battuta del cursore, con il tempo che c'è già: poi cambialo qui"
              onClick={() => {
                const n = Math.max(1, battutaIn(g, cursore))
                setGriglia(aggiungiMarcatore(g, n), `Marcatore sulla battuta ${n}`)
                setMarcatoreScelto(n)
              }}
            >
              + Marcatore
            </button>
          </div>
        )}

        <div className="gruppo" role="group" aria-label="Dissolvenze">
          <span className="segmenti" role="radiogroup" aria-label="Cambio di sezione">
            <button
              role="radio"
              aria-checked={netto}
              title="Cambio netto sulla battuta, senza click: per i cambi esplosivi"
              onClick={() => {
                if (!netto) ultimoSalto.current = bozza.dissolvenze_ms.salto
                modifica((b) => conSalto(b, 'netto', ultimoSalto.current), 'Cambio di sezione netto')
              }}
            >
              <IconaNetto /> netto
            </button>
            <button
              role="radio"
              aria-checked={!netto}
              title="La sezione nuova entra mentre quella di prima sfuma"
              onClick={() => modifica((b) => conSalto(b, 'dissolvenza', ultimoSalto.current), 'Cambio di sezione in dissolvenza')}
            >
              <IconaSalto /> dissolvenza
            </button>
          </span>
          {!netto && (
            <label className="campo" title="Durata della dissolvenza quando si salta a un'altra sezione">
              <input
                type="number"
                min="0"
                value={bozza.dissolvenze_ms.salto}
                aria-label="salto (ms)"
                onChange={(e) => fineDissolvenza('salto', Number(e.target.value))}
              />
              <span>ms</span>
            </label>
          )}
          <label className="campo" title="Dissolvenza alla giunzione del loop">
            <IconaRipete />
            <input
              type="number"
              min="0"
              value={bozza.dissolvenze_ms.loop}
              aria-label="loop (ms)"
              onChange={(e) => fineDissolvenza('loop', Number(e.target.value))}
            />
            <span>ms</span>
          </label>
        </div>

        <div className="gruppo" role="group" aria-label="Giro">
          <label
            className="campo stretto"
            title="I cambi di sezione aspettano ogni N battute, contate dall'inizio della sezione che suona. Ogni sezione può avere il suo giro."
          >
            <span>giro ogni</span>
            <input
              type="number"
              min="1"
              step="1"
              value={giroBrano}
              aria-label="giro del brano (battute)"
              onChange={(e) => nuovoGiroBrano(e.target.value)}
            />
            <span>{giroBrano === 1 ? 'battuta' : 'battute'}</span>
          </label>
        </div>

        <div className="gruppo zoom" role="group" aria-label="Zoom">
          <button className="icona" onClick={() => setZoom(Math.max(0, livello - 1))} disabled={livello === 0} aria-label="Allontana" title="Allontana">
            <IconaAllontana />
          </button>
          <button
            className="icona"
            onClick={() => setZoom(Math.min(livelli.length - 1, livello + 1))}
            disabled={livello === livelli.length - 1}
            aria-label="Avvicina"
            title="Avvicina"
          >
            <IconaAvvicina />
          </button>
        </div>
      </div>
      {g && grigliaProposta && (
        <p className="suggerimento proposta">
          Proposta dall'analisi: ascolta dal cursore e controlla che le battute cadano sui colpi.
        </p>
      )}

      <Waveform
        picchi={onda.picchi}
        puntiAlSecondo={onda.punti_al_secondo}
        scheda={bozza}
        pixelAlSecondo={pixel}
        onPrendiGriglia={() => (grigliaPresa.current = bozza.griglia)}
        onSpostaGriglia={(delta) => grigliaPresa.current && setGriglia(spostaGriglia(grigliaPresa.current, delta), 'Spostata la griglia', gesto('griglia'))}
        onSpostaBattuta={(n, t, sola) => grigliaPresa.current && setGriglia(spostaBattuta(grigliaPresa.current, n, t, sola), `Spostata la battuta ${n}`, gesto('battuta'))}
        rinominando={rinominando}
        onAvviaRinomina={(i) => {
          setSelezionata(i)
          setRinominando(i)
        }}
        onRinomina={(i, nome) => modifica((b) => rinomina(b, i, nome), `Rinominata in ${nome}`, gesto(`nome-${i}`))}
        onFineRinomina={() => setRinominando(null)}
        onTogliMarcatore={(n) => bozza.griglia && setGriglia(togliMarcatore(bozza.griglia, n), `Tolto il marcatore della battuta ${n}`)}
        marcatoreScelto={marcatore?.battuta ?? null}
        onScegliMarcatore={setMarcatoreScelto}
        cursore={cursore}
        testina={testina}
        selezionata={selezionata}
        suona={suona}
        vaiA={vaiA}
        onCursore={(t, libero) => {
          setCursore(aggancia(t, g, agganciaAttivo && !libero))
          setMarcatoreScelto(null)
        }}
        tratto={tratto}
        onTratto={(nuovo, libero) => {
          setTratto(nuovo && { da: aggancia(nuovo.da, g, agganciaAttivo && !libero), a: aggancia(nuovo.a, g, agganciaAttivo && !libero) })
          setBattuteTratto(null)
        }}
        sospetti={sospetti}
        onSospetto={vaiAlSospetto}
        onDoppioClic={doppioClic}
        onSeleziona={setSelezionata}
        onSposta={sposta}
        onPre={pre}
      />

      <div className="cursore-azioni">
        <span className="lettura-cursore" aria-label="Cursore">
          <span className="tempo">{formatMinutiSecondi(cursore)}</span>
          {g && <span className="artista">battuta {formatBattute(cursore, g)}</span>}
        </span>
        <button className="icona" onClick={() => ascolta(cursore)} aria-label="Ascolta dal cursore" title="Ascolta dal cursore">
          <IconaAscoltaCursore />
        </button>
        <button
          className="icona"
          onClick={() => modifica((b) => aggiungiSezione(b, cursore), 'Nuova sezione')}
          aria-label="Nuova sezione al cursore"
          title="Nuova sezione al cursore"
        >
          <IconaNuovaSezione />
        </button>
        {tratto && (
          <span className="tratto-azioni" role="group" aria-label="Tratto selezionato" data-aiuto="tratto">
            <span className="artista">Tratto {nomeTratto(tratto)}</span>
            <button disabled={!g || lavoro !== null} onClick={() => analizzaTratto(tratto)} title="L'analisi propone i marcatori solo qui; le battute fuori restano dove sono">
              Analizza questo tratto
            </button>
            {g && (
              <>
                <label className="campo stretto" title="Quante battute ci sono dall'inizio alla fine del tratto">
                  <input
                    type="number"
                    min="1"
                    value={battuteTratto ?? battuteNelTratto(g, tratto.da, tratto.a)}
                    aria-label="battute nel tratto"
                    onChange={(e) => setBattuteTratto(Number(e.target.value))}
                  />
                  <span>battute</span>
                </label>
                <button
                  title="L'inizio e la fine del tratto sono due «uno»: il BPM viene dalle battute in mezzo"
                  onClick={() => {
                    const n = battuteTratto ?? battuteNelTratto(g, tratto.da, tratto.a)
                    setGriglia(daDueBattute(g, tratto.da, tratto.a, n), `BPM da ${n} battute`)
                  }}
                >
                  BPM dal tratto
                </button>
              </>
            )}
            <button className="icona" aria-label="Togli la selezione" title="Togli la selezione" onClick={() => setTratto(null)}>
              ×
            </button>
          </span>
        )}
      </div>

      <table className="sezioni-editor" data-aiuto="lista">
        <thead>
          <tr>
            <th>Sezione</th>
            <th>Inizio</th>
            <th>Pre-sezione</th>
            <th>A fine sezione</th>
            <th aria-label="Azioni" />
          </tr>
        </thead>
        <tbody>
          {bozza.sezioni.map((s, i) => (
            <Fragment key={i}>
            <tr className={classiRiga(i)} onClick={() => setSelezionata(i)}>
              <td>
                {suona === i && (
                  <span className="in-riproduzione" role="img" aria-label="In riproduzione" title="In riproduzione">
                    <IconaAscolta size={12} />
                  </span>
                )}
                <input className="nome" value={s.nome} aria-label="Nome della sezione" onChange={(e) => modifica((b) => rinomina(b, i, e.target.value), `Rinominata in ${e.target.value}`, gesto(`nome-${i}`))} />
                {derivate[i].vuota && (
                  <span className="avviso-vuota" title="La pre-sezione dopo copre tutto il corpo: questa sezione non va in loop">
                    corpo vuoto
                  </span>
                )}
              </td>
              <td>
                <span className="campo">
                  <input
                    type="number"
                    step="0.001"
                    value={secondi(s.inizio_s)}
                    aria-label={`Inizio di ${s.nome}`}
                    onChange={(e) => modifica((b) => spostaSegnaposto(b, i, Number(e.target.value)), `Spostato l'inizio di ${s.nome}`, gesto(`inizio-${i}`))}
                  />
                  <span>s</span>
                </span>
                {g && <span className="battuta">batt. {formatBattute(s.inizio_s, g)}</span>}
              </td>
              <td>
                <span className="pre">
                  <label className="interruttore" title="Un crescendo prima della sezione, che le appartiene">
                    <input
                      type="checkbox"
                      checked={s.pre_s !== null}
                      onChange={(e) =>
                        modifica(
                          (b) => impostaPre(b, i, e.target.checked ? s.inizio_s - (g ? lunghezzaBattuta(g, s.inizio_s) : 2) : null),
                          e.target.checked ? `Pre-sezione di ${s.nome}` : `Tolta la pre-sezione di ${s.nome}`,
                        )
                      }
                      aria-label={`Pre-sezione di ${s.nome}`}
                    />
                  </label>
                  {s.pre_s !== null && (
                    <span className="campo">
                      <input
                        type="number"
                        step="0.001"
                        value={secondi(s.pre_s)}
                        aria-label={`Inizio della pre-sezione di ${s.nome}`}
                        onChange={(e) => modifica((b) => impostaPre(b, i, Number(e.target.value)), `Pre-sezione di ${s.nome}`, gesto(`pre-${i}`))}
                      />
                      <span>s</span>
                    </span>
                  )}
                </span>
              </td>
              <td>
                <span className="segmenti" role="radiogroup" aria-label={`Che cosa fa ${s.nome} alla fine`}>
                  {(['loop', 'prosegui'] as const).map((valore) => (
                    <button
                      key={valore}
                      role="radio"
                      aria-checked={s.a_fine === valore}
                      onClick={() => modifica((b) => cambiaFine(b, i, valore), `${s.nome} ${valore === 'loop' ? 'si ripete' : 'prosegue'}`)}
                      title={valore === 'loop' ? 'Si ripete finché non scegli un\'altra sezione' : 'Prosegue nella sezione dopo'}
                    >
                      {valore === 'loop' ? <IconaRipete /> : <IconaProsegue />}
                      {valore === 'loop' ? 'si ripete' : 'prosegue'}
                    </button>
                  ))}
                </span>
              </td>
              <td className="azioni">
                <button
                  className={`icona avanzate-apri${s.giro_battute !== undefined || s.dissolvenza_ms !== undefined ? ' con-valori' : ''}`}
                  onClick={() => apriAvanzate(i)}
                  aria-expanded={avanzate.has(i)}
                  aria-controls={`avanzate-${i}`}
                  aria-label={`Impostazioni avanzate di ${s.nome}`}
                  title={
                    s.giro_battute !== undefined || s.dissolvenza_ms !== undefined
                      ? 'Avanzate: questa sezione ha una transizione o un giro suoi'
                      : 'Avanzate: transizione e giro di questa sezione'
                  }
                >
                  <IconaAvanzate />
                </button>
                <button
                  className="icona"
                  onClick={() => ascolta(derivate[i].pre_s)}
                  aria-label={`Ascolta ${s.nome}`}
                  title="Ascolta da dove si entra in questa sezione"
                >
                  <IconaAscolta />
                </button>
                <button
                  className="icona pericolo"
                  onClick={() => modifica((b) => eliminaSezione(b, i), `Eliminata ${s.nome}`)}
                  disabled={bozza.sezioni.length <= 1}
                  aria-label={`Elimina ${s.nome}`}
                  title={`Elimina ${s.nome}`}
                >
                  <IconaElimina />
                </button>
              </td>
            </tr>
            {avanzate.has(i) && (
              <tr id={`avanzate-${i}`} className={`avanzate ${classiRiga(i)}`} onClick={() => setSelezionata(i)}>
                <td colSpan={5}>
                  <div className="avanzate-corpo">
                    <div className="avanzate-gruppo">
                      <span className="avanzate-nome" title="Come si entra in questa sezione e come gira il suo loop">
                        Transizione
                      </span>
                      <span className="segmenti" role="radiogroup" aria-label={`Transizione di ${s.nome}`}>
                        {(
                          [
                            ['brano', 'come il brano', 'Vale la dissolvenza del brano'],
                            ['netta', 'netta', 'Cambio netto sulla battuta, senza click'],
                            ['dissolvenza', 'dissolvenza', 'La sezione entra mentre quella di prima sfuma'],
                          ] as const
                        ).map(([tipo, testo, aiuto]) => (
                          <button
                            key={tipo}
                            role="radio"
                            aria-checked={transizioneSezione(s) === tipo}
                            title={aiuto}
                            onClick={() =>
                              modifica(
                                (b) =>
                                  impostaDissolvenzaSezione(
                                    b,
                                    i,
                                    tipo === 'brano' ? null : tipo === 'netta' ? 0 : dissolvenzaDiPartenza(b),
                                  ),
                                `Transizione di ${s.nome}: ${testo}`,
                              )
                            }
                          >
                            {testo}
                          </button>
                        ))}
                      </span>
                      {s.dissolvenza_ms === undefined ? (
                        <span className="artista">
                          {saltoNetto(bozza.dissolvenze_ms.salto) ? 'netta' : `${bozza.dissolvenze_ms.salto} ms`}
                        </span>
                      ) : (
                        s.dissolvenza_ms > 0 && (
                          <label className="campo" title="Durata della dissolvenza di questa sezione">
                            <input
                              type="number"
                              min="1"
                              step="1"
                              value={s.dissolvenza_ms}
                              aria-label={`Dissolvenza di ${s.nome} (ms)`}
                              onChange={(e) => {
                                const ms = leggiIntero(e.target.value, 1)
                                if (ms !== null)
                                  modifica((b) => impostaDissolvenzaSezione(b, i, ms), `Dissolvenza di ${s.nome}`, gesto(`diss-${i}`))
                              }}
                            />
                            <span>ms</span>
                          </label>
                        )
                      )}
                    </div>
                    <div className="avanzate-gruppo">
                      <span className="avanzate-nome" title="I cambi aspettano ogni N battute, contate dall'inizio di questa sezione">
                        Giro
                      </span>
                      <span className="segmenti" role="radiogroup" aria-label={`Giro di ${s.nome}`}>
                        <button
                          role="radio"
                          aria-checked={s.giro_battute === undefined}
                          title="Vale il giro del brano"
                          onClick={() => modifica((b) => impostaGiroSezione(b, i, null), `Giro di ${s.nome}: come il brano`)}
                        >
                          come il brano
                        </button>
                        <button
                          role="radio"
                          aria-checked={s.giro_battute !== undefined}
                          title="Un giro solo per questa sezione"
                          onClick={() =>
                            s.giro_battute === undefined &&
                            modifica((b) => impostaGiroSezione(b, i, b.giro_battute ?? 1), `Giro proprio di ${s.nome}`)
                          }
                        >
                          ogni N battute
                        </button>
                      </span>
                      {s.giro_battute === undefined ? (
                        <span className="artista">{giroBrano === 1 ? '1 battuta' : `${giroBrano} battute`}</span>
                      ) : (
                        <label className="campo stretto" title="I cambi aspettano ogni N battute, contate dall'inizio della sezione">
                          <input
                            type="number"
                            min="1"
                            step="1"
                            value={s.giro_battute}
                            aria-label={`Giro di ${s.nome} (battute)`}
                            onChange={(e) => {
                              const n = leggiIntero(e.target.value, 1)
                              if (n !== null) modifica((b) => impostaGiroSezione(b, i, n), `Giro di ${s.nome}`, gesto(`giro-${i}`))
                            }}
                          />
                          <span>{s.giro_battute === 1 ? 'battuta' : 'battute'}</span>
                        </label>
                      )}
                    </div>
                  </div>
                </td>
              </tr>
            )}
            </Fragment>
          ))}
          <tr className={`fine ${classiRiga('fine')}`} onClick={() => setSelezionata('fine')}>
            <td>
              <span className="nome-fine">
                <IconaFine /> END
              </span>
            </td>
            <td>
              <span className="campo">
                <input
                  type="number"
                  step="0.001"
                  value={secondi(bozza.fine_s)}
                  aria-label="Fine (END)"
                  onChange={(e) => modifica((b) => spostaSegnaposto(b, 'fine', Number(e.target.value)), 'Spostata la fine', gesto('fine'))}
                />
                <span>s</span>
              </span>
            </td>
            <td colSpan={2} className="artista">
              {coda
                ? `La coda fino a ${formatMinutiSecondi(bozza.durata_s)} è la sezione END: suona e chiude il brano.`
                : 'Fine del brano. Spostala prima per fare della coda una sezione.'}
            </td>
            <td className="azioni">
              {coda && (
                <button className="icona" onClick={() => ascolta(bozza.fine_s)} aria-label="Ascolta END" title="Ascolta la coda">
                  <IconaAscolta />
                </button>
              )}
            </td>
          </tr>
        </tbody>
      </table>
      <p className="riga-aiuto" aria-live="off">
        {fraseAiuto(zona)}
      </p>
    </section>
  )
}
