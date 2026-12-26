import { useCallback, useEffect, useMemo, useRef, useState, type Ref, type RefObject } from 'react'
import { api } from './api'
import type { StatoLento } from './lib/player-store'
import { ComandiContesto, useComandi, type Comandi } from './comandi'
import { BarraAlta } from './components/BarraAlta'
import {
  PaginaAlbum,
  PaginaAlbumTutti,
  PaginaArtista,
  PaginaArtisti,
  PaginaBrani,
  PaginaCerca,
  PaginaPlaylist,
  PaginaPlaylistTutte,
  PaginaPreferiti,
} from './components/libreria/Pagine'
import { PlayerBar } from './components/PlayerBar'
import { QueueView } from './components/QueueView'
import { SettingsView } from './components/SettingsView'
import { AvvisoAggiornamento } from './components/AvvisoAggiornamento'
import { SheetEditor, type SalvaScheda, type TastiEditor } from './components/SheetEditor'
import { PaginaSoundboard } from './components/soundboard/PaginaSoundboard'
import { PaginaSoundboardTutte } from './components/soundboard/PaginaSoundboardTutte'
import { Sidebar } from './components/Sidebar'
import { LibreriaProvider } from './libreria'
import { useLibreria } from './libreria-contesto'
import {
  avanti,
  esitoEditor,
  indietro,
  inizio,
  PAGINA_SCORCIATOIE_EDITOR,
  vai,
  type Navigazione,
  type Pagina,
} from './lib/navigazione'
import { chiudiConEsc, pannelloAperto } from './lib/chiusuraEsc'
import { segnaModifiche } from './lib/desktop'
import { prossimaRipetizione } from './lib/ripeti'
import { PASSO_SALTO_S, posizioneDopoSalto, shortcutFor, staScrivendo, tastoDelRadio } from './lib/shortcuts'
import { SoundboardProvider, type TastiSoundboard } from './soundboard'
import { useModalitaBrowser } from './useModalitaBrowser'
import { useRiavvioMotore } from './useRiavvioMotore'
import { PlayerStoreContesto, usePlayer } from './usePlayer'
import { sezioniElenchi } from './useSezioniElenchi'
import { useSwipeNavigazione } from './useSwipeNavigazione'

const PASSO_VOLUME = 0.05
const DURATA_AVVISO_MS = 4000

function App() {
  const { stato, collegato, store } = usePlayer()
  const [navigazione, setNavigazione] = useState<Navigazione>(() => inizio({ tipo: 'album' }))
  const [ricerca, setRicerca] = useState('')
  const [editor, setEditor] = useState<string | null>(null)
  const [sporco, setSporco] = useState(false)
  // l'editor nascosto mentre si guardano le scorciatoie in Impostazioni: l'indice della pagina da cui è partito
  const [sospeso, setSospeso] = useState<number | null>(null)
  const [avviso, setAvviso] = useState<string | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const statoRef = useRef(stato)
  const tastiSoundboard = useRef<TastiSoundboard>(() => false)
  const tastiEditor = useRef<TastiEditor>(null)
  const salvaEditor = useRef<SalvaScheda>(null)
  const campoRicerca = useRef<HTMLInputElement>(null)
  useEffect(() => {
    statoRef.current = stato
  }, [stato])

  const mostraAvviso = useCallback((testo: string) => {
    window.clearTimeout(timer.current)
    setAvviso(testo)
    timer.current = window.setTimeout(() => setAvviso(null), DURATA_AVVISO_MS)
  }, [])

  // anche chiudendo la finestra dell'app desktop
  useEffect(() => segnaModifiche(sporco), [sporco])

  // su Linux l'app sta in una scheda del browser: batte per il server e offre «Esci»
  const { esci, chiusa } = useModalitaBrowser(sporco, mostraAvviso)

  // R5.5: uscire dall'editor con modifiche non salvate chiede conferma
  const lasciaEditor = useCallback(() => {
    if (sporco && !window.confirm('La scheda ha modifiche non salvate. Uscire senza salvarle?')) return false
    setEditor(null)
    setSospeso(null)
    setSporco(false)
    return true
  }, [sporco])

  const sposta = useCallback(
    (cambia: (n: Navigazione) => Navigazione) => {
      if (editor) {
        // Indietro dalle scorciatoie riporta all'editor com'era, senza conferma: non si è mai usciti
        if (esitoEditor(sospeso, cambia(navigazione)) === 'riprendi') setSospeso(null)
        else if (!lasciaEditor()) return
      }
      setNavigazione(cambia)
    },
    [editor, sospeso, navigazione, lasciaEditor],
  )

  // l'icona delle scorciatoie nell'editor: Impostazioni sopra la pagina dell'editor, che resta in memoria
  const apriScorciatoie = useCallback(() => {
    setSospeso(navigazione.indice)
    setNavigazione((n) => vai(n, PAGINA_SCORCIATOIE_EDITOR))
  }, [navigazione.indice])

  // swipe a due dita sul trackpad: Indietro e Avanti come i pulsanti della barra alta
  useSwipeNavigazione((verso) => {
    if (verso === 'indietro' && navigazione.indice > 0) sposta(indietro)
    if (verso === 'avanti' && navigazione.indice < navigazione.pagine.length - 1) sposta(avanti)
  })

  const azione = useCallback(
    (nome: string, corpo: unknown = {}) => {
      return api
        .azione(nome, corpo)
        .then(() => {})
        .catch((e: Error) => mostraAvviso(e.message))
    },
    [mostraAvviso],
  )

  useEffect(() => {
    const scrivendo = (e: KeyboardEvent) => {
      const bersaglio = e.target as HTMLElement
      return staScrivendo({
        tag: bersaglio.tagName,
        type: (bersaglio as HTMLInputElement).type ?? '',
        editable: bersaglio.isContentEditable,
      })
    }
    const delRadio = (e: KeyboardEvent) => {
      const bersaglio = e.target as HTMLInputElement
      return tastoDelRadio({ tag: bersaglio.tagName, type: bersaglio.type ?? '' }, e.key)
    }
    // con il fuoco dentro una tendina (tasto destro) o un dialogo (elenco dei tasti) i tasti sono suoi
    const inUnMenu = (e: KeyboardEvent) => (e.target as HTMLElement).closest?.('[role="menu"], [role="dialog"]') != null
    // con il fuoco nell'elenco dei risultati di Cerca suoni, frecce, Home, End e Spazio sono suoi
    const inUnaLista = (e: KeyboardEvent) =>
      (e.target as HTMLElement).closest?.('[role="listbox"]') != null &&
      ['ArrowUp', 'ArrowDown', 'Home', 'End', ' '].includes(e.key)
    const premi = (e: KeyboardEvent) => {
      if (inUnMenu(e)) return
      // il pannello a tutta finestra (Cerca suoni) si chiude con Esc, senza sfumare i suoni
      if (e.key === 'Escape' && !e.shiftKey && chiudiConEsc()) {
        e.preventDefault()
        return
      }
      if (inUnaLista(e)) return
      // frecce e Spazio su un radio a fuoco muovono la scelta: né volume, né play, né sezioni
      if (delRadio(e)) return
      // sulla pagina della soundboard i tasti dei riquadri vengono prima di quelli del lettore
      // nell'editor della scheda i suoi tasti (annulla, salva…) vengono prima di quelli del lettore
      // sotto un pannello a tutta finestra i riquadri non suonano; Maiusc+Esc ferma comunque i suoni
      const riquadriLibri = !pannelloAperto() || e.key === 'Escape'
      if (tastiEditor.current?.(e) || (riquadriLibri && tastiSoundboard.current(e))) {
        e.preventDefault()
        return
      }
      const scorciatoia = shortcutFor({
        key: e.key,
        scrivendo: scrivendo(e),
        ctrl: e.ctrlKey,
        meta: e.metaKey,
        alt: e.altKey,
        shift: e.shiftKey,
        adaptive: statoRef.current?.adaptive_attivo,
      })
      const s = statoRef.current
      if (!scorciatoia || !s) return
      e.preventDefault()
      if (scorciatoia === 'play-pausa') azione(s.trasporto === 'suona' ? 'pausa' : 'play')
      if (scorciatoia === 'muto') azione('muto', { muto: !s.muto })
      if (scorciatoia === 'volume-su') azione('volume', { volume: Math.min(1, s.volume + PASSO_VOLUME) })
      if (scorciatoia === 'volume-giu') azione('volume', { volume: Math.max(0, s.volume - PASSO_VOLUME) })
      if (scorciatoia === 'sezione-successiva') azione('sezione-successiva')
      if (scorciatoia === 'sezione-precedente') azione('sezione-precedente')
      if (scorciatoia === 'sezione-successiva-fine') azione('sezione-successiva', { quando: 'fine' })
      if (scorciatoia === 'sezione-precedente-fine') azione('sezione-precedente', { quando: 'fine' })
      if (scorciatoia === 'sezione-successiva-subito') azione('sezione-successiva', { quando: 'subito' })
      if (scorciatoia === 'sezione-precedente-subito') azione('sezione-precedente', { quando: 'subito' })
      if (scorciatoia === 'brano-successivo') azione('successivo')
      if (scorciatoia === 'brano-precedente') azione('precedente')
      if (scorciatoia === 'ripetizione') azione('ripeti', { modo: prossimaRipetizione(s.ripeti) })
      if (scorciatoia === 'shuffle') azione('casuale', { attivo: !s.casuale })
      if (scorciatoia === 'sezioni-elenchi') sezioniElenchi.alterna()
      if (scorciatoia === 'salto-avanti' || scorciatoia === 'salto-indietro') {
        const passo = scorciatoia === 'salto-avanti' ? PASSO_SALTO_S : -PASSO_SALTO_S
        if (s.brano) azione('posizione', { secondi: posizioneDopoSalto(store.posizione(), passo, s.brano.durata_s) })
      }
      if (scorciatoia === 'cerca') {
        campoRicerca.current?.focus()
        campoRicerca.current?.select()
      }
    }
    // lo spazio non deve "cliccare" il pulsante o la casella selezionati: il browser lo fa al rilascio
    const rilascia = (e: KeyboardEvent) => {
      if (e.key === ' ' && !scrivendo(e) && !delRadio(e) && !inUnMenu(e) && !inUnaLista(e)) e.preventDefault()
    }
    window.addEventListener('keydown', premi, true)
    window.addEventListener('keyup', rilascia, true)
    return () => {
      window.removeEventListener('keydown', premi, true)
      window.removeEventListener('keyup', rilascia, true)
    }
  }, [azione, store])

  if (chiusa) {
    return <main className="avvio">Bardloop è chiuso. Puoi chiudere questa scheda.</main>
  }

  if (!stato) {
    return <main className="avvio">{collegato ? 'Carico il lettore…' : 'Mi collego al server…'}</main>
  }

  const comandi: Comandi = {
    azione,
    vai: (pagina: Pagina) => sposta((n) => vai(n, pagina)),
    apriScheda: (id: string) => {
      setSospeso(null)
      setEditor(id)
    },
    avviso: mostraAvviso,
    branoCorrente: stato.brano?.id ?? null,
    suona: stato.trasporto === 'suona',
    ascolto: {
      brano: stato.brano?.id ?? null,
      sezione: stato.adaptive_attivo ? stato.sezione : null,
      inAttesa: stato.in_attesa?.sezione ?? null,
      passaggio: stato.passaggio,
    },
  }

  const corrente = navigazione.pagine[navigazione.indice]
  const paginaSoundboard = !editor && corrente.tipo === 'soundboard' ? corrente.id : null

  return (
    <PlayerStoreContesto.Provider value={store}>
    <LibreriaProvider avviso={mostraAvviso} pronta={stato.libreria_pronta}>
      <ComandiContesto.Provider value={comandi}>
        <SoundboardProvider
          pagina={paginaSoundboard}
          tasti={tastiSoundboard}
          vista={stato.soundboard}
          avviso={mostraAvviso}
        >
          <Corpo
            stato={stato}
            collegato={collegato}
            esci={esci}
            navigazione={navigazione}
            sposta={sposta}
            ricerca={ricerca}
            setRicerca={setRicerca}
            editor={editor}
            lasciaEditor={lasciaEditor}
            sospeso={sospeso !== null}
            apriScorciatoie={apriScorciatoie}
            sporco={sporco}
            setSporco={setSporco}
            tastiEditor={tastiEditor}
            salvaEditor={salvaEditor}
            campoRicerca={campoRicerca}
          />
          <div className="avviso" role="status" aria-live="polite">
            {avviso ?? stato.errore ?? ''}
          </div>
        </SoundboardProvider>
      </ComandiContesto.Provider>
    </LibreriaProvider>
    </PlayerStoreContesto.Provider>
  )
}

type CorpoProps = {
  stato: StatoLento
  collegato: boolean
  esci: (() => void) | null
  navigazione: Navigazione
  sposta: (cambia: (n: Navigazione) => Navigazione) => void
  ricerca: string
  setRicerca: (testo: string) => void
  editor: string | null
  lasciaEditor: () => boolean
  /** L'editor è aperto ma nascosto: si stanno guardando le scorciatoie */
  sospeso: boolean
  apriScorciatoie: () => void
  sporco: boolean
  setSporco: (sporco: boolean) => void
  tastiEditor: Ref<TastiEditor>
  salvaEditor: RefObject<SalvaScheda | null>
  /** La casella di ricerca della barra alta, per Mod+F e Mod+L */
  campoRicerca: RefObject<HTMLInputElement | null>
}

function Pagina({ pagina, ricerca, stato }: { pagina: Pagina; ricerca: string; stato: StatoLento }) {
  switch (pagina.tipo) {
    case 'album':
      return <PaginaAlbumTutti />
    case 'album-dettaglio':
      return <PaginaAlbum id={pagina.id} />
    case 'artisti':
      return <PaginaArtisti />
    case 'artista':
      return <PaginaArtista nome={pagina.nome} />
    case 'brani':
      return <PaginaBrani />
    case 'cerca':
      return <PaginaCerca testo={ricerca} />
    case 'preferiti':
      return <PaginaPreferiti />
    case 'playlist-tutte':
      return <PaginaPlaylistTutte />
    case 'playlist':
      return <PaginaPlaylist id={pagina.id} />
    case 'soundboard-tutte':
      return <PaginaSoundboardTutte />
    case 'soundboard':
      return <PaginaSoundboard key={pagina.id} id={pagina.id} nuova={pagina.nuova} cerca={pagina.cerca} />
    case 'coda':
      return <QueueView stato={stato} />
    case 'impostazioni':
      return <SettingsView stato={stato} gruppoScorciatoie={pagina.gruppo} />
  }
}

function Corpo({ stato, collegato, esci, navigazione, sposta, ricerca, setRicerca, editor, lasciaEditor, sospeso, apriScorciatoie, sporco, setSporco, tastiEditor, salvaEditor, campoRicerca }: CorpoProps) {
  const { aggiorna } = useLibreria()
  const { azione, avviso } = useComandi()
  const riavvioProvato = useRiavvioMotore(stato.motore.stato)
  const pagina = navigazione.pagine[navigazione.indice]
  const contenuto = useRef<HTMLElement>(null)
  const editorInVista = editor !== null && !sospeso
  // dov'era scorsa la pagina dell'editor prima di guardare le scorciatoie
  const scorrimentoEditor = useRef(0)

  // una pagina nuova parte dall'alto, come in un browser
  useEffect(() => {
    contenuto.current?.scrollTo(0, 0)
  }, [pagina])
  // tornando all'editor dalle scorciatoie riprende da dove era
  useEffect(() => {
    if (editorInVista) contenuto.current?.scrollTo(0, scorrimentoEditor.current)
  }, [editorInVista])

  // dopo il salvataggio di una scheda il brano diventa "Adaptive" negli elenchi
  const chiudiEditor = useMemo(
    () => () => {
      const chiuso = lasciaEditor()
      if (chiuso) aggiorna()
      return chiuso
    },
    [lasciaEditor, aggiorna],
  )

  return (
    <div className="app">
      <Sidebar pagina={editorInVista ? null : pagina} inCoda={stato.coda.length} collegato={collegato} esci={esci} />
      <main className="contenuto" ref={contenuto}>
        <BarraAlta
          indietro={navigazione.indice > 0 ? () => sposta(indietro) : null}
          avanti={navigazione.indice < navigazione.pagine.length - 1 ? () => sposta(avanti) : null}
          ricerca={ricerca}
          campo={campoRicerca}
          cerca={(testo) => {
            setRicerca(testo)
            sposta((n) => vai(n, { tipo: 'cerca' }))
          }}
        />
        <AvvisoAggiornamento sporco={sporco} salva={() => salvaEditor.current?.() ?? Promise.resolve(true)} />
        {stato.motore.stato === 'errore' && (
          <p className="banner errore">
            Il motore audio non funziona: {stato.motore.messaggio}.{' '}
            {riavvioProvato && 'Bardloop ha già provato a riavviarlo da sola. '}Libreria e schede restano usabili;
            prova "Riavvia motore" nelle Impostazioni.
          </p>
        )}
        {editor && (
          // nascosto, non smontato: le modifiche non salvate restano mentre si guardano le scorciatoie
          <div style={{ display: sospeso ? 'none' : 'contents' }}>
            <SheetEditor
              key={editor}
              branoId={editor}
              stato={stato}
              azione={azione}
              avviso={avviso}
              onSporco={setSporco}
              tasti={tastiEditor}
              salvataggio={salvaEditor}
              onSalvata={aggiorna}
              onChiudi={chiudiEditor}
              attivo={!sospeso}
              onScorciatoie={() => {
                scorrimentoEditor.current = contenuto.current?.scrollTop ?? 0
                apriScorciatoie()
              }}
            />
          </div>
        )}
        {!editorInVista && <Pagina pagina={pagina} ricerca={ricerca} stato={stato} />}
      </main>
      <PlayerBar stato={stato} />
    </div>
  )
}

export default App
