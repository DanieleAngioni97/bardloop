import { Fragment, useCallback, useEffect, useMemo, useImperativeHandle, useRef, useState, type Ref } from 'react'
import { api, type Sospetto } from '../api'
import type { StatoLento } from '../lib/player-store'
import { useDallaPosizione, usePlayerStore } from '../usePlayer'
import { fraseAiuto, zonaAiuto, type ZonaAiuto } from '../lib/aiuto'
import { etichettaTasto, sistemaCorrente, tastiDi, titoloConTasto } from '../lib/scorciatoie'
import type { Punto } from '../lib/menu'
import { applicaVoceMenuOnda, contestoEstensioni, puntoDelMenu, vociMenuOnda, type ContestoMenuOnda, type IdVoceMenuOnda, type VoceMenuOnda } from '../lib/menu-onda'
import { vociMenuExtra } from '../lib/estensioni'
import { annulla, corrente, fai, inizia, ripeti, vaiA as tornaA, type Cronologia } from '../lib/cronologia'
import { accogliDaFuori, uguali } from '../lib/cambio-da-fuori'
import { tastoSceglieMarcatore } from '../lib/gesti-battuta'
import { comandoEditor, staScrivendo } from '../lib/shortcuts'
import {
  aggancia,
  agganciaAiConfini,
  aggiungiSezione,
  battuteNelTratto,
  bersaglioCanc,
  cambiaFine,
  conAnalisiDelleSezioni,
  conConfineTratto,
  confiniSezione,
  conGrigliaAzzerata,
  conGrigliaProposta,
  conSospettiDelTratto,
  conSalto,
  dissolvenzaDiPartenza,
  derivaSezioni,
  eliminaSezione,
  errori,
  ETICHETTA_AZZERA_GRIGLIA,
  etichettaTolto,
  GRIGLIA_INIZIALE,
  grigliaPerIlClic,
  haSezioniProprie,
  impostaDissolvenzaSezione,
  impostaGiroBrano,
  impostaGiroSezione,
  impostaPre,
  leggiIntero,
  senzaMarcatore,
  transizioneSezione,
  passoCursore,
  playEditor,
  rinomina,
  selezioneVicina,
  sezioneCheSuona,
  sospettoVicino,
  saltoNetto,
  spostaSegnaposto,
  suonaDaPunto,
  TRATTO_MINIMO_S,
  trattoTra,
  trattoAgganciato,
  trattoDelMarcatore,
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
  stiraFinoA,
  spostaDiBattiti,
  spostaGriglia,
  unoQui,
  type Griglia,
} from '../lib/tempo'
import { LIVELLI_ZOOM, livelloDopoPassi, pixelAlSecondoVista, servonoPicchiFini, zoomPossibili } from '../lib/vista'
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
  IconaGuida,
  IconaRegistro,
  IconaAvvicina,
  IconaChiudi,
  IconaElimina,
  IconaFine,
  IconaNetto,
  IconaNuovaSezione,
  IconaPausa,
  IconaProsegue,
  IconaRipete,
  IconaSalto,
} from './Icone'
import { CampoNumero } from './CampoNumero'
import { MenuAzioni, type Apertura } from './MenuAzioni'
import { Metronomo } from './Metronomo'
import { useChiudiFuori } from '../useChiudiFuori'
import { clicSeEditorNonAttivo, clicUscendoDallEditor } from '../lib/clic-editor'
import { rinominaStandard } from '../lib/nomi-sezioni'
import { Onda } from './Onda'
import { PannelloRampa } from './PannelloRampa'
import { PannelloTap } from './PannelloTap'
import { GuidaTempo } from './GuidaTempo'
import { PannelloExtraAperto, PulsantiPannelliExtra, StratiExtra } from './EstensioniEditor'
import { RigaAiuto } from './RigaAiuto'
import { Waveform } from './Waveform'

const ANALISI = 'Analizzo il brano (qualche secondo)'
const ANALISI_GRIGLIA = 'Cerco la griglia nel brano (qualche secondo)'
const ANALISI_TRATTO = 'Analizzo il tratto (qualche secondo)'

type Props = {
  branoId: string
  stato: StatoLento
  azione: (nome: string, corpo?: unknown) => void
  avviso: (testo: string) => void
  onSporco: (sporco: boolean) => void
  onChiudi: () => void
  /** Apre le scorciatoie in Impostazioni; l'editor resta in memoria, con le modifiche non salvate */
  onScorciatoie: () => void
  /** Falso mentre l'editor è nascosto (si guardano le scorciatoie): i suoi tasti stanno fermi */
  attivo: boolean
  /** I tasti dell'editor, letti dall'App prima delle scorciatoie del lettore */
  tasti: Ref<TastiEditor>
  /** Il salvataggio, per chi deve salvare la scheda prima di riavviare l'app; vero se non c'è più niente da salvare */
  salvataggio?: Ref<SalvaScheda>
  /** Dopo ogni salvataggio riuscito: gli elenchi dei brani rileggono le sezioni */
  onSalvata?: () => void
}

export type TastiEditor = (e: KeyboardEvent) => boolean
export type SalvaScheda = () => Promise<boolean>

// come MIN_TAIL_S nel backend: una coda più corta non diventa la sezione END
const CODA_MINIMA_S = 0.1

const SALVO = 'Salvo…'

const secondi = (t: number) => t.toFixed(3)

/** Una voce del menu del tasto destro, qualunque ne sia l'origine: il menu la mostra e la esegue. */
type VoceDelMenu = {
  id: string
  etichetta: string
  dettaglio?: string
  scorciatoia?: VoceMenuOnda['scorciatoia']
  attiva?: boolean
  motivo?: string
  esegui: () => void
}

type StatoMenuOnda = { apertura: Punto; t: number; rombo: number | null; sezione: number | null; riga?: boolean }

export function SheetEditor({
  branoId,
  stato,
  azione,
  avviso,
  onSporco,
  onChiudi,
  onScorciatoie,
  attivo,
  tasti,
  salvataggio,
  onSalvata,
}: Props) {
  const [originale, setOriginale] = useState<Scheda | null>(null)
  // la revisione che la vista del lettore dà alla scheda di questo brano, e l'ultima che l'editor conosce:
  // quella del proprio ultimo salvataggio, o quella già vista (anche prima del render)
  const revisione = stato.revisioni_schede?.[branoId] ?? 0
  const revisioneNota = useRef(revisione)
  const [nuova, setNuova] = useState(false)
  // ogni modifica della bozza passa dalla cronologia: annulla, ripeti e registro (Q11, Q22)
  const [cronologia, setCronologia] = useState<Cronologia<Scheda> | null>(null)
  const bozza = cronologia ? corrente(cronologia) : null
  // un gesto = un clic, un trascinamento o un campo dal focus all'uscita: le sue modifiche
  // diventano una voce sola della cronologia
  const gestoN = useRef(0)
  // il tocco del tap tempo: lo mette il pannello del marcatore, e il tasto T lo chiama
  const tappa = useRef<(() => void) | null>(null)
  const gesto = (tipo: string) => `${tipo}-${gestoN.current}`
  const modifica = useCallback((cambia: (b: Scheda) => Scheda, etichetta: string, gesto: string | null = null) => {
    setCronologia((c) => (c ? fai(c, cambia(corrente(c)), etichetta, gesto) : c))
  }, [])
  const [onda, setOnda] = useState<{ punti_al_secondo: number; picchi: number[] } | null>(null)
  const [zoom, setZoom] = useState(2)
  // il livello più recente, anche prima del render: più passi di rotella ravvicinati si sommano invece di ripartire dallo stesso
  const zoomCorrente = useRef(zoom)
  useEffect(() => {
    zoomCorrente.current = zoom
  }, [zoom])
  // i picchi fitti (1000 al secondo) si chiedono la prima volta che lo zoom li richiede
  const [ondaFine, setOndaFine] = useState<{ branoId: string; onda: { punti_al_secondo: number; picchi: number[] } } | null>(null)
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
  // il menu del tasto destro sull'onda: dove si è aperto, il punto cliccato e il rombo sotto il puntatore
  // `riga`: il menu si è aperto sulla riga di una sezione dell'elenco, e ha solo le voci delle estensioni
  const [menuOnda, setMenuOnda] = useState<StatoMenuOnda | null>(null)
  const trattoAzioni = useRef<HTMLSpanElement>(null)
  const [zona, setZona] = useState<ZonaAiuto | null>(null)
  const sistema = sistemaCorrente()
  // pannelli chiusi di default: l'editor resta pulito (Q22)
  // 'registro', 'guida-tempo' o l'id di un pannello aggiuntivo
  const [pannello, setPannello] = useState<string | null>(null)
  // i pannelli della testata (registro, guida, estensioni) si chiudono con un clic fuori o con Esc
  useChiudiFuori(
    pannello !== null,
    () => setPannello(null),
    (el) => el.closest('.pannello-editor, [data-apre-pannello]') !== null,
  )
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

  // sul pixel che la vista usa davvero (su un brano lunghissimo i livelli alti non ci sono): niente picchi fitti scaricati per niente
  const durataScheda = originale?.durata_s
  const serveFine = durataScheda !== undefined && servonoPicchiFini(pixelAlSecondoVista(durataScheda, zoom))
  const haFine = ondaFine?.branoId === branoId
  useEffect(() => {
    if (!serveFine || haFine) return
    let attivo = true
    api
      .formaOnda(branoId, 1000)
      .then((fine) => attivo && setOndaFine({ branoId, onda: fine }))
      .catch((e: Error) => avviso(e.message))
    return () => {
      attivo = false
    }
  }, [serveFine, haFine, branoId, avviso])

  const sporco = useMemo(
    () => nuova || !uguali(bozza, originale),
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
    setLavoro(SALVO)
    try {
      const { scheda: salvata, revisione: mia } = await api.salvaScheda(branoId, bozza)
      revisioneNota.current = Math.max(revisioneNota.current, mia)
      setOriginale(salvata)
      // il server può normalizzare la scheda: si annota solo se è cambiata davvero
      setCronologia((c) => (c && !uguali(corrente(c), salvata) ? fai(c, salvata, 'Scheda salvata') : c))
      setNuova(false)
      avviso('Scheda salvata')
      onSalvata?.()
      return true
    } catch (e) {
      avviso(`Non salvata: ${(e as Error).message}`)
      return false
    } finally {
      setLavoro(null)
    }
  }, [bozza, sporco, lavoro, branoId, avviso, onSalvata])
  useImperativeHandle(salvataggio, () => salva, [salva])

  // Un altro client o uno strumento ha salvato la scheda di questo brano: la vista del lettore ne conta
  // i salvataggi, e una revisione più alta di quella che l'editor conosce è «da fuori». Si rilegge una
  // volta, e se la scheda è diversa da quella che l'editor conosce diventa una voce della cronologia.
  // Ctrl+Z torna alla bozza di prima, modifiche non salvate comprese.
  // Mentre il proprio salvataggio è in corso la revisione nuova può essere la sua: si aspetta la risposta.
  const salvando = lavoro === SALVO
  const pronta = cronologia !== null
  useEffect(() => {
    if (!pronta || salvando || revisione <= revisioneNota.current) return
    revisioneNota.current = revisione
    void (async () => {
      const trovata = await api.scheda(branoId)
      // un salvataggio partito durante la lettura la supera: la risposta del proprio salvataggio decide
      if (!trovata || !originale || revisioneNota.current > revisione || uguali(originale, trovata)) return
      setOriginale(trovata)
      setNuova(false)
      setCronologia((c) => (c ? (accogliDaFuori(c, originale, trovata) ?? c) : c))
      avviso(`Scheda cambiata da fuori: ${tastiDi('annulla', sistemaCorrente())} torna a prima`)
    })().catch((e: Error) => avviso(e.message))
  }, [pronta, salvando, revisione, originale, branoId, avviso])

  const vaiAlSospetto = useCallback(
    (x: Sospetto) => {
      setCursore(x.inizio_s)
      setMarcatoreScelto(null)
      setVaiA((v) => ({ t: x.inizio_s, n: (v?.n ?? 0) + 1 }))
      avviso(x.nota)
    },
    [avviso],
  )

  const scegliMarcatore = useCallback((n: number | null) => {
    setMarcatoreScelto(n)
    if (n !== null) setSelezionata(null)
  }, [])
  // un marcatore che non c'è o è il primo lascia la bozza com'è: niente voce nel registro
  const togliMarcatoreN = useCallback(
    (n: number) => {
      modifica((b) => senzaMarcatore(b, n), etichettaTolto(n))
      setMarcatoreScelto(null)
    },
    [modifica],
  )

  // App chiama questa funzione prima delle scorciatoie del lettore: un tasto preso qui non va oltre
  useImperativeHandle(
    tasti,
    () => (e: KeyboardEvent) => {
      if (!attivo) return false
      const bersaglio = e.target as HTMLElement
      // su un rombo a fuoco Invio e Spazio lo scelgono (ci pensa il rombo): non suonano né rinominano
      if (tastoSceglieMarcatore(e.key) && bersaglio.closest?.('[data-rombo]')) return true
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
      else if (comando === 'aiuto') onScorciatoie()
      else if (comando === 'tap-tempo') {
        // il pannello c'è solo con la griglia accesa: senza, il tasto non fa niente
        if (!tappa.current) return false
        tappa.current()
      } else if (comando === 'play-pausa') {
        // lo stesso del pulsante: sul brano dell'editor come lo Spazio del lettore, su un altro lo carica
        const { chiamata } = playEditor(stato, branoId)
        if (chiamata) azione(chiamata.azione, chiamata.corpo)
      } else if (!bozza) return false
      else if (comando === 'nuova-sezione') {
        const nuova = aggiungiSezione(bozza, cursore)
        if (nuova === bozza) avviso('Qui non può iniziare una sezione: sposta il cursore')
        else {
          modifica(() => nuova, 'Nuova sezione')
          setSelezionata(nuova.sezioni.findIndex((s) => s.inizio_s === cursore))
        }
      } else if (comando === 'elimina-sezione') {
        // scegliere un marcatore deseleziona la sezione, e viceversa: Canc ha un solo bersaglio
        if (selezionata === null && bersaglioCanc(bozza.griglia, marcatoreScelto, selezionata) === 'marcatore' && marcatoreScelto !== null) {
          togliMarcatoreN(marcatoreScelto)
          return true
        }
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
    [attivo, onScorciatoie, salva, bozza, cursore, selezionata, marcatoreScelto, togliMarcatoreN, modifica, avviso, sospetti, vaiAlSospetto, stato, branoId, azione],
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
  // il metronomo serve solo qui: chiudendo l'editor, cambiando schermata o brano, o nascondendolo per
  // le scorciatoie (resta montato), si spegne anche nel motore
  const clicAdesso = useRef(stato.clic)
  useEffect(() => {
    clicAdesso.current = stato.clic
  }, [stato.clic])
  useEffect(() => {
    const corpo = clicSeEditorNonAttivo(attivo, clicAdesso.current)
    if (corpo) api.azione('clic', corpo).catch((e: Error) => avviso(e.message))
  }, [attivo, avviso])
  useEffect(
    () => () => {
      const corpo = clicUscendoDallEditor(clicAdesso.current)
      if (corpo) api.azione('clic', corpo).catch((e: Error) => avviso(e.message))
    },
    [avviso],
  )

  // R5.4: il lettore va sul brano, poi alla posizione da ascoltare
  useEffect(() => {
    if (daAscoltare.current === null) return
    if (stato.brano?.id === branoId && stato.trasporto === 'suona') {
      azione('posizione', { secondi: daAscoltare.current })
      daAscoltare.current = null
    }
  }, [stato.brano?.id, stato.trasporto, branoId, azione])

  // la posizione arriva 20 volte al secondo: l'editor si ridisegna solo quando cambia la sezione che suona
  const store = usePlayerStore()
  const suona = useDallaPosizione((posizione_s) =>
    bozza ? sezioneCheSuona({ ...stato, posizione_s }, branoId, bozza) : null,
  )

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
  const livelli = zoomPossibili(bozza.durata_s, LIVELLI_ZOOM)
  const livello = Math.min(zoom, livelli.length - 1)
  const pixel = pixelAlSecondoVista(bozza.durata_s, zoom)
  // col magnete una battuta trascinata vicino a un confine di sezione (inizio, pre-sezione, fine) cade lì
  const sulConfine = (t: number) =>
    agganciaAiConfini(t, [...bozza.sezioni.flatMap((s) => (s.pre_s === null ? [s.inizio_s] : [s.pre_s, s.inizio_s])), bozza.fine_s], pixel, agganciaAttivo)
  const ondaUsata = servonoPicchiFini(pixel) && ondaFine?.branoId === branoId ? ondaFine.onda : onda
  const testina = stato.brano?.id === branoId
  // due evidenziazioni (Q14): la sezione che suona e quella su cui si lavora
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

  // doppio clic sull'onda: il cursore va lì e il brano suona da lì in adaptive, da fermo, in pausa,
  // in caricamento o con un altro brano nel lettore; l'aggancio è quello dei clic
  const doppioClic = (t: number, libero: boolean) => {
    const punto = aggancia(t, g, agganciaAttivo && !libero)
    setCursore(punto)
    const { azione: nome, corpo } = suonaDaPunto(branoId, punto)
    azione(nome, corpo)
  }

  const play = playEditor(stato, branoId)

  const analizza = async () => {
    setLavoro(ANALISI)
    try {
      // con sezioni messe dall'utente l'analisi riparte da quelle: ritocca la sua griglia solo dove
      // l'audio la smentisce (senza griglia la fa) e le sposta con le battute, senza buttarle; una
      // scheda nuova prende la bozza intera
      const proprie = haSezioniProprie(bozza)
      const richiestaBrano = proprie
        ? { ...(bozza.griglia ? { griglia: bozza.griglia } : {}), sezioni: bozza.sezioni }
        : undefined
      const { scheda: analisi, sospetti: trovati } = await api.analizza(branoId, richiestaBrano)
      if (proprie) modifica((b) => conAnalisiDelleSezioni(b, analisi), 'Analisi del brano con le tue sezioni')
      else modifica(() => analisi, 'Analisi del brano')
      setSospetti(trovati)
      setGrigliaProposta(analisi.griglia !== null)
      const regge = JSON.stringify(analisi.griglia) === JSON.stringify(bozza.griglia)
      avviso(
        !proprie
          ? 'Bozza dell\'analisi pronta: ascoltala, correggila e salva'
          : !bozza.griglia
            ? 'Griglia fatta sulle tue sezioni, che restano sulle loro battute: ascolta i punti da controllare e salva'
            : regge
              ? 'La tua griglia regge: l\'audio non la smentisce, niente da ritoccare'
              : 'Griglia ritoccata dove i colpi la smentiscono, le tue sezioni seguono le battute: ascolta e salva',
      )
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
    modifica((b) => (b.griglia === griglia ? b : { ...b, griglia }), etichetta, gestoGriglia)
  const nomeTratto = (t: { da: number; a: number }) => `${formatMinutiSecondi(t.da)}–${formatMinutiSecondi(t.a)}`
  const analizzaTratto = async (t: { da: number; a: number }, etichetta = `Analisi del tratto ${nomeTratto(t)}`) => {
    if (!bozza?.griglia) return
    setLavoro(ANALISI_TRATTO)
    try {
      const richiestaTratto = { griglia: bozza.griglia, da_s: t.da, a_s: t.a, sezioni: bozza.sezioni }
      const { scheda: analisi, sospetti: trovati } = await api.analizza(branoId, richiestaTratto)
      if (analisi.griglia) setGriglia(analisi.griglia, etichetta)
      setSospetti((vecchi) => conSospettiDelTratto(vecchi, trovati, t.da, t.a))
      setGrigliaProposta(true)
    } catch (e) {
      avviso(`Analisi del tratto non riuscita: ${(e as Error).message}`)
    } finally {
      setLavoro(null)
    }
  }

  // «Analizza la sezione»: il tratto è esattamente tra i suoi confini, senza aggancio
  const analizzaSezione = (i: number) => {
    const confini = confiniSezione(bozza, i)
    setTratto(confini)
    setBattuteTratto(null)
    void analizzaTratto(confini, `Analisi della sezione ${nomeDi(i)}`)
  }
  const cambiaEstremoTratto = (estremo: 'da' | 'a', valore: number) => {
    setTratto((t) => t && conConfineTratto(t, estremo, valore, bozza.durata_s))
    setBattuteTratto(null)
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
  const eseguiVoceMenu = (id: IdVoceMenuOnda, c: ContestoMenuOnda) => {
    if (id === 'ascolta') {
      const punto = puntoDelMenu(c)
      setCursore(punto)
      void ascolta(punto)
    } else if (id === 'rampa') {
      // la rampa vuole il BPM di arrivo: il fuoco va sul campo nel pannello del tratto
      const campo = trattoAzioni.current?.querySelector<HTMLInputElement>('input[aria-label="BPM di arrivo"]')
      campo?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      campo?.focus()
      campo?.select()
    } else if (id === 'analizza-tratto') {
      if (tratto) void analizzaTratto(tratto)
    } else if (id === 'rinomina-sezione') {
      // come Invio sulla sezione scelta: il campo del nome si apre sull'onda
      if (c.sezione === null) return
      setSelezionata(c.sezione)
      setRinominando(c.sezione)
    } else {
      const esito = applicaVoceMenuOnda(id, c)
      if (!esito) return
      // sulla bozza di adesso, non su quella di quando il menu si è aperto
      modifica((b) => applicaVoceMenuOnda(id, { ...c, scheda: b })?.scheda ?? b, esito.etichetta)
      if (esito.selezionaSezione !== undefined) setSelezionata(esito.selezionaSezione)
      if (esito.scegliMarcatore !== undefined) scegliMarcatore(esito.scegliMarcatore)
      else if (id === 'togli-marcatore') setMarcatoreScelto(null)
    }
  }
  // I gruppi di voci del menu in `m`: quelle native che decide `vociMenuOnda` (a gruppi) e quelle delle
  // estensioni. Il menu mostra i gruppi non vuoti, con una linea in mezzo.
  const gruppiMenuDi = (m: StatoMenuOnda): VoceDelMenu[][] => {
    const base = {
      t: m.t,
      scheda: bozza,
      rombo: m.rombo,
      sezione: m.sezione,
      caricamento: stato.brano?.id === branoId && stato.trasporto === 'caricamento',
      occupato: lavoro !== null,
      battuteTratto,
    }
    const extraDi = (c: ContestoMenuOnda): VoceDelMenu[] => vociMenuExtra(contestoEstensioni(c, branoId, setPannello))
    // sulla riga di una sezione il punto è il suo inizio esatto, senza aggancio né tratto, e restano le voci delle estensioni
    if (m.riga) return [extraDi({ ...base, agganciaAttivo: false, tratto: null })].filter((g) => g.length > 0)
    const c: ContestoMenuOnda = { ...base, agganciaAttivo, tratto }
    const nativi = vociMenuOnda(c).reduce<VoceMenuOnda[][]>((gruppi, v) => {
      if (gruppi.at(-1)?.[0].gruppo === v.gruppo) gruppi.at(-1)!.push(v)
      else gruppi.push([v])
      return gruppi
    }, [])
    return [...nativi.map((g) => g.map((v) => ({ ...v, esegui: () => eseguiVoceMenu(v.id, c) }))), extraDi(c)].filter(
      (g) => g.length > 0,
    )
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
              <span className="non-salvata" title={`Ci sono modifiche non salvate: ${tastiDi('salva', sistema)} per salvarle`}>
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
          title={`Torna alla scheda salvata; ${tastiDi('annulla', sistema)} la riporta indietro`}
        >
          Annulla modifiche
        </button>
        <button
          className="primario"
          onClick={salva}
          disabled={!sporco || problemi.length > 0 || lavoro !== null}
          title={titoloConTasto('Salva la scheda', 'salva', sistema)}
        >
          Salva
        </button>
        <button
          className="icona"
          aria-pressed={pannello === 'registro'}
          data-apre-pannello
          aria-label="Registro delle modifiche"
          title="Registro delle modifiche: torna a un punto qualsiasi"
          onClick={() => setPannello(pannello === 'registro' ? null : 'registro')}
        >
          <IconaRegistro />
        </button>
        <button
          className="icona"
          aria-pressed={pannello === 'guida-tempo'}
          data-apre-pannello
          aria-label="Guida al tempo"
          title="Guida al tempo: le ricette per tempo, rampe, metro e tap tempo"
          data-aiuto="guida-tempo"
          onClick={() => setPannello(pannello === 'guida-tempo' ? null : 'guida-tempo')}
        >
          <IconaGuida />
        </button>
        <PulsantiPannelliExtra aperto={pannello} onScegli={setPannello} />
        <button
          className="icona aiuto"
          aria-label="Scorciatoie"
          title={titoloConTasto('Tutte le scorciatoie, in Impostazioni', 'aiuto', sistema)}
          onClick={onScorciatoie}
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
        {pannello === 'guida-tempo' && (
          <div className="pannello-editor pannello-guida">
            <GuidaTempo sistema={sistema} />
          </div>
        )}
        <PannelloExtraAperto id={pannello} branoId={branoId} sporco={sporco} />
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
                  onClick={() => setGriglia(unoQui(g, testina && stato.trasporto === 'suona' ? store.posizione() : cursore), 'L\'uno è qui')}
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
                disabled={lavoro !== null || conGrigliaAzzerata(bozza) === bozza}
                title={`Toglie tutti i marcatori tranne il primo e riporta il primo uno a 0 s: poi puoi rilanciare Analizza. ${tastiDi('annulla', sistema)} la riporta indietro`}
                onClick={() => {
                  modifica(conGrigliaAzzerata, ETICHETTA_AZZERA_GRIGLIA)
                  setMarcatoreScelto(null)
                  setGrigliaProposta(false)
                }}
              >
                Azzera griglia
              </button>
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
            <PannelloTap
              tasto={tastiDi('tap-tempo', sistema)}
              onUsa={(bpm) => cambiaMarcatoreScelto({ bpm }, 'BPM dal tap tempo', null)}
              tappa={tappa}
            />
            <button
              disabled={marcatore.battuta === 0}
              title={
                marcatore.battuta === 0
                  ? "Il primo marcatore resta: dà il tempo dall'inizio"
                  : titoloConTasto('Toglie il marcatore scelto (o quello al cursore): continua il tempo di quello prima', 'elimina-sezione', sistema) +
                    `. Anche ${etichettaTasto('Alt', sistema)}+clic o doppio clic sul rombo`
              }
              onClick={() => togliMarcatoreN(marcatore.battuta)}
            >
              Togli
            </button>
            <button
              title="Nuovo marcatore sulla battuta del cursore, con il tempo che c'è già: poi cambialo qui"
              onClick={() => {
                const n = Math.max(1, battutaIn(g, cursore))
                setGriglia(aggiungiMarcatore(g, n), `Marcatore sulla battuta ${n}`)
                scegliMarcatore(n)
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
        picchi={ondaUsata.picchi}
        puntiAlSecondo={ondaUsata.punti_al_secondo}
        scheda={bozza}
        pixelAlSecondo={pixel}
        onZoom={(passi) => {
          const prima = Math.min(zoomCorrente.current, livelli.length - 1)
          const dopo = livelloDopoPassi(zoomCorrente.current, passi, livelli.length)
          zoomCorrente.current = dopo
          setZoom(dopo)
          // false: il livello non cambia (già al massimo o al minimo), l'onda non si sposta
          return dopo !== prima
        }}
        onPrendiGriglia={() => (grigliaPresa.current = bozza.griglia)}
        onSpostaGriglia={(delta) => grigliaPresa.current && setGriglia(spostaGriglia(grigliaPresa.current, delta), 'Spostata la griglia', gesto('griglia'))}
        onSpostaBattuta={(n, t, sola) => grigliaPresa.current && setGriglia(spostaBattuta(grigliaPresa.current, n, sulConfine(t), sola), `Spostata la battuta ${n}`, gesto('battuta'))}
        onStiraBattuta={(n, t) => grigliaPresa.current && setGriglia(stiraFinoA(grigliaPresa.current, n, sulConfine(t)), `Stirato il tratto fino alla battuta ${n}`, gesto('battuta'))}
        rinominando={rinominando}
        onRinomina={(i, nome) => modifica((b) => rinomina(b, i, nome), `Rinominata in ${nome}`, gesto(`nome-${i}`))}
        onFineRinomina={() => setRinominando(null)}
        onTogliMarcatore={togliMarcatoreN}
        marcatoreScelto={marcatore?.battuta ?? null}
        marcatoreSelezionato={selezionata === null ? marcatoreScelto : null}
        onScegliMarcatore={scegliMarcatore}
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
        onEstendiTratto={(t) => {
          setTratto(trattoTra(cursore, t, g, agganciaAttivo))
          setBattuteTratto(null)
          // si lavora sul tratto: Canc non deve togliere un marcatore scelto prima
          setMarcatoreScelto(null)
        }}
        onMenu={({ x, y, t, rombo, sezione }) => setMenuOnda({ apertura: { x, y }, t, rombo, sezione })}
        onTrattoTraMarcatori={(t) => {
          const tra = g ? trattoDelMarcatore(g, t, bozza.durata_s) : null
          if (!tra) return
          setTratto(tra)
          setBattuteTratto(null)
          // si lavora sul tratto: Canc non deve togliere un marcatore scelto prima
          setMarcatoreScelto(null)
        }}
        onTratto={(nuovo, libero) => {
          setTratto(nuovo && trattoAgganciato(nuovo, g, agganciaAttivo && !libero))
          setBattuteTratto(null)
        }}
        strati={<StratiExtra branoId={branoId} scheda={bozza} pixelAlSecondo={pixel} apriPannello={setPannello} />}
        sospetti={sospetti}
        onSospetto={vaiAlSospetto}
        onDoppioClic={doppioClic}
        onSeleziona={setSelezionata}
        onSposta={sposta}
        onPre={pre}
      />

      {menuOnda && (
        <MenuAzioni
          etichetta="Azioni sull'onda"
          senzaPulsante
          apertura={menuOnda.apertura}
          onApertura={(a: Apertura) => {
            if (a === null) setMenuOnda(null)
          }}
        >
          {gruppiMenuDi(menuOnda).map((voci, g) => (
            <Fragment key={g}>
              {g > 0 && <hr />}
              {voci.map((v) => (
                <button
                  key={v.id}
                  role="menuitem"
                  className={v.dettaglio || v.scorciatoia ? 'con-dettaglio' : undefined}
                  aria-disabled={v.attiva === false || undefined}
                  title={v.motivo}
                  onClick={() => v.esegui()}
                >
                  {v.etichetta}
                  {(v.dettaglio || v.scorciatoia) && (
                    <span className="dettaglio">
                      {v.dettaglio}
                      {v.scorciatoia && <kbd className="tasto-voce">{tastiDi(v.scorciatoia, sistema)}</kbd>}
                    </span>
                  )}
                </button>
              ))}
            </Fragment>
          ))}
        </MenuAzioni>
      )}

      <div className="cursore-azioni">
        <button
          className={`icona play-editor${play.mostra === 'carico' ? ' in-caricamento' : ''}`}
          onClick={() => play.chiamata && azione(play.chiamata.azione, play.chiamata.corpo)}
          disabled={play.chiamata === null}
          aria-label={play.mostra === 'pausa' ? 'Pausa' : play.mostra === 'carico' ? 'Carico il brano' : 'Play'}
          title={
            play.mostra === 'pausa'
              ? titoloConTasto('Pausa', 'play-pausa', sistema)
              : play.mostra === 'carico'
                ? 'Carico il brano'
                : stato.brano?.id === branoId
                  ? titoloConTasto('Play', 'play-pausa', sistema)
                  : `${titoloConTasto('Play', 'play-pausa', sistema)}: carica questo brano nel lettore`
          }
          data-aiuto="play"
        >
          {play.mostra === 'carico' ? <Onda etichetta="Carico il brano" /> : play.mostra === 'pausa' ? <IconaPausa /> : <IconaAscolta />}
        </button>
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
          title={titoloConTasto('Nuova sezione al cursore', 'nuova-sezione', sistema)}
        >
          <IconaNuovaSezione />
        </button>
        <button
          disabled={rinominaStandard(bozza) === bozza}
          onClick={() => modifica(rinominaStandard, 'Sezioni rinominate INTRO, A, B…')}
          title={`Rinomina tutte le sezioni in ordine di inizio: INTRO, A, B, C… (${tastiDi('annulla', sistema)} la riporta indietro)`}
        >
          Nomi standard
        </button>
        {tratto && (
          <span className="tratto-azioni" ref={trattoAzioni} role="group" aria-label="Tratto selezionato" data-aiuto="tratto">
            <span className="artista">Tratto da</span>
            <CampoNumero
              valore={Math.round(tratto.da * 1000) / 1000}
              min={0}
              max={Math.max(0, tratto.a - TRATTO_MINIMO_S)}
              step={0.001}
              unita="s"
              etichetta="inizio del tratto (s)"
              onSalva={(n) => cambiaEstremoTratto('da', n)}
            />
            <span className="artista">a</span>
            <CampoNumero
              valore={Math.round(tratto.a * 1000) / 1000}
              min={tratto.da + TRATTO_MINIMO_S}
              max={bozza.durata_s}
              step={0.001}
              unita="s"
              etichetta="fine del tratto (s)"
              onSalva={(n) => cambiaEstremoTratto('a', n)}
            />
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
                <PannelloRampa
                  key={`${tratto.da}-${tratto.a}`}
                  griglia={g}
                  tratto={tratto}
                  battute={battuteTratto ?? battuteNelTratto(g, tratto.da, tratto.a)}
                  onApplica={setGriglia}
                />
              </>
            )}
            <button className="icona" aria-label="Togli la selezione" title="Togli la selezione" onClick={() => setTratto(null)}>
              ×
            </button>
          </span>
        )}
      </div>

      {/* la tabella scorre da sola quando la finestra è stretta, la pagina no */}
      <div className="sezioni-scorri">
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
              <tr
                className={classiRiga(i)}
                onClick={() => setSelezionata(i)}
                onContextMenu={(e) => {
                  // un campo di testo tiene il suo menu (copia, incolla); la riga ne ha uno solo se le estensioni hanno voci per lei
                  if ((e.target as HTMLElement).closest('input, textarea')) return
                  const m: StatoMenuOnda = { apertura: { x: e.clientX, y: e.clientY }, t: s.inizio_s, rombo: null, sezione: i, riga: true }
                  if (gruppiMenuDi(m).length === 0) return
                  e.preventDefault()
                  setMenuOnda(m)
                }}
              >
                <td>
                  {/* il play sta accanto al nome e diventa ciano mentre la sezione suona */}
                  <button
                    className={`icona ascolta-sezione${suona === i ? ' in-riproduzione' : ''}`}
                    onClick={() => ascolta(derivate[i].pre_s)}
                    aria-label={`Ascolta ${s.nome}`}
                    title={suona === i ? 'In riproduzione: riascolta da dove si entra in questa sezione' : 'Ascolta da dove si entra in questa sezione'}
                  >
                    <IconaAscolta />
                  </button>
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
                    className="icona"
                    disabled={!g || lavoro !== null}
                    onClick={() => analizzaSezione(i)}
                    aria-label={`Analizza la sezione ${s.nome}`}
                    title={g ? 'Analizza la sezione: dal suo inizio all\'inizio della successiva; i marcatori cambiano solo lì' : 'Accendi la griglia per analizzare la sezione'}
                  >
                    <IconaAnalizza />
                  </button>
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
      </div>
      <RigaAiuto frase={fraseAiuto(zona, sistema)} />
    </section>
  )
}
