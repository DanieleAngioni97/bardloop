import { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type ReactNode, type Ref } from 'react'
import { api } from './api'
import { daVista, type Soundboard, type VistaSoundboard } from './lib/soundboard'
import { suonoDelTasto } from './lib/pagina-soundboard'
import { staScrivendo } from './lib/shortcuts'
import { SoundboardContesto, type GestorePagina, type SoundboardApi } from './soundboard-contesto'

// Suona il motore (Pd), decide il server: qui solo le soundboard salvate, i tasti e le richieste all'API.
const PASSO_MS = 100

const leggiTutte = () => api.soundboard().then((elenco) => Promise.all(elenco.map((t) => api.tavola(t.id))))

/** Risponde true se il tasto è della soundboard (e l'ha già usato). */
export type TastiSoundboard = (e: KeyboardEvent) => boolean

/**
 * `pagina`: la soundboard aperta nella vista principale; i suoi tasti hanno la precedenza su quelli del lettore.
 * `tasti`: dove il provider mette la sua funzione per i tasti, che App chiama per prima.
 * `vista`: la chiave `soundboard` dello stato del lettore (WebSocket).
 */
type Props = {
  pagina: string | null
  tasti: Ref<TastiSoundboard>
  vista: VistaSoundboard | undefined
  avviso: (testo: string) => void
  children: ReactNode
}

export function SoundboardProvider({ pagina, tasti, vista, avviso, children }: Props) {
  const [tavole, setTavole_] = useState<Soundboard[]>([])
  // le soundboard più recenti, anche prima del prossimo render (aggiorna dopo un'attesa)
  const ultime = useRef<Soundboard[]>([])
  const setTavole = useCallback((cambia: Soundboard[] | ((ts: Soundboard[]) => Soundboard[])) => {
    ultime.current = typeof cambia === 'function' ? cambia(ultime.current) : cambia
    setTavole_(ultime.current)
  }, [])
  const gestorePagina = useRef<GestorePagina | null>(null)
  const registraPagina = useCallback((gestore: GestorePagina) => {
    gestorePagina.current = gestore
    return () => {
      if (gestorePagina.current === gestore) gestorePagina.current = null
    }
  }, [])
  const [ora, setOra] = useState(() => Date.now())
  const stato = useMemo(() => daVista(vista), [vista])

  const errore = useCallback((e: Error) => avviso(e.message), [avviso])

  const ricarica = useCallback(() => leggiTutte().then(setTavole), [setTavole])

  useEffect(() => {
    let vivo = true
    leggiTutte()
      .then((ts) => vivo && setTavole(ts))
      .catch(errore)
    return () => {
      vivo = false
    }
  }, [errore, setTavole])

  // aprire la pagina carica i suoni nel motore, così il primo tasto suona subito; anche dopo un
  // riavvio del motore, che li dimentica tutti
  const motoreVuoto = !vista || Object.keys(vista.file).length === 0
  useEffect(() => {
    if (pagina)
      api
        .azioneSoundboard(`${encodeURIComponent(pagina)}/apri`)
        .catch(errore)
  }, [pagina, motoreVuoto, errore])

  // orologio dei riquadri: serve solo a disegnare i colpi che finiscono e lo "Sfuma…"
  const inMoto = stato.colpi.length > 0 || (vista?.sfuma_fino_ms ?? 0) > ora
  useEffect(() => {
    if (!inMoto) return
    const passo = window.setInterval(() => setOra(Date.now()), PASSO_MS)
    return () => window.clearInterval(passo)
  }, [inMoto])

  const azione = useCallback(
    (percorso: string, corpo: unknown = {}) => {
      api.azioneSoundboard(percorso, corpo).catch(errore)
    },
    [errore],
  )

  const premi = useCallback(
    (tavola: string, suono: string) => azione(`${encodeURIComponent(tavola)}/premi/${encodeURIComponent(suono)}`),
    [azione],
  )

  const fermaTutto = useCallback((subito = false) => azione('ferma', { subito }), [azione])

  // il numero dell'ultimo salvataggio di ogni soundboard: la risposta di uno vecchio non copre le modifiche nuove
  const salvataggi = useRef(new Map<string, number>())
  const salva = useCallback(
    (tavola: Soundboard) => {
      // subito nell'interfaccia, poi sul server
      setTavole((ts) => ts.map((t) => (t.id === tavola.id ? tavola : t)))
      const numero = (salvataggi.current.get(tavola.id) ?? 0) + 1
      salvataggi.current.set(tavola.id, numero)
      api
        .salvaTavola(tavola)
        .then((risposta) => {
          // il server la rimette in ordine (id orfani tolti dalle scene, suoni senza gruppo): vale la sua
          if (salvataggi.current.get(tavola.id) !== numero || JSON.stringify(risposta) === JSON.stringify(tavola)) return
          setTavole((ts) => ts.map((t) => (t.id === risposta.id ? risposta : t)))
        })
        .catch((e: Error) => {
          errore(e)
          // la soundboard salvata resta quella di prima: si torna a lei
          ricarica().catch(errore)
        })
    },
    [errore, ricarica, setTavole],
  )

  const api_ = useMemo<SoundboardApi>(
    () => ({
      tavole,
      attiva: vista?.attiva ?? null,
      stato,
      file: vista?.file ?? {},
      ora_ms: ora,
      volume: vista?.volume ?? 1,
      musicaAbbassata: vista?.musica_abbassata ?? false,
      setVolume: (v) => azione('volume', { volume: v }),
      registraFile: (file) => api.importaSuono(file),
      registraImmagine: async (file) => (await api.importaImmagine(file)).file,
      premi,
      scena: (tavola, scena) => azione(`${encodeURIComponent(tavola)}/scena/${encodeURIComponent(scena)}`),
      volumeSuono: (tavola, suono, v) => {
        setTavole((ts) =>
          ts.map((t) =>
            t.id === tavola ? { ...t, suoni: t.suoni.map((x) => (x.id === suono ? { ...x, volume: v } : x)) } : t,
          ),
        )
        api.volumeSuono(tavola, suono, v).catch(errore)
      },
      fermaTutto,
      sfumaFino: vista?.sfuma_fino_ms ?? 0,
      chiudi: () => azione('chiudi'),
      salva,
      aggiorna: (id, cambia) => {
        const tavola = ultime.current.find((t) => t.id === id)
        if (tavola) salva(cambia(tavola))
      },
      avviso,
      crea: async (dati) => {
        const nuova = await api.creaTavola(dati?.nome ?? `Soundboard ${tavole.length + 1}`, dati?.ambientazione)
        setTavole((ts) => [...ts, nuova])
        return nuova
      },
      elimina: (id) => {
        setTavole((ts) => ts.filter((t) => t.id !== id))
        api.eliminaTavola(id).catch(errore)
      },
      registraPagina,
    }),
    [tavole, vista, stato, ora, azione, premi, fermaTutto, salva, errore, avviso, setTavole, registraPagina],
  )

  // tasti: quelli dei riquadri sulla pagina della soundboard, Esc ovunque se qualcosa suona.
  // App chiama questa funzione prima delle scorciatoie del lettore: un tasto preso qui non va oltre.
  useImperativeHandle(
    tasti,
    () => (e: KeyboardEvent) => {
      // la pagina aperta ha i suoi tasti (cambia momento, annulla, elimina…): prima di tutto il resto
      if (gestorePagina.current?.tasto(e)) return true
      const bersaglio = e.target as HTMLElement
      const scrivendo = staScrivendo({
        tag: bersaglio.tagName,
        type: (bersaglio as HTMLInputElement).type ?? '',
        editable: bersaglio.isContentEditable,
      })
      if (scrivendo || e.ctrlKey || e.metaKey || e.altKey) return false
      // anche durante la sfumata: Maiuscolo + Esc la interrompe e ferma subito
      const sfuma = (vista?.sfuma_fino_ms ?? 0) > Date.now()
      if (e.key === 'Escape' && (stato.accesi.length > 0 || stato.colpi.length > 0 || sfuma)) {
        fermaTutto(e.shiftKey)
        return true
      }
      const tavola = tavole.find((t) => t.id === pagina)
      if (!tavola || e.repeat) return false
      // in Modifica i riquadri non suonano: si sistemano
      const suono = suonoDelTasto(tavola, e.key, gestorePagina.current?.modifica ?? false)
      if (!suono) return false
      premi(tavola.id, suono)
      return true
    },
    [stato, vista, tavole, pagina, premi, fermaTutto],
  )

  return <SoundboardContesto.Provider value={api_}>{children}</SoundboardContesto.Provider>
}
