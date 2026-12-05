import { createContext, useContext, useEffect, useState, useSyncExternalStore } from 'react'
import { api } from './api'
import { creaPlayerStore, type PlayerStore, type StatoLento } from './lib/player-store'

const RIPROVA_MS = 1000

/** Lo store del lettore: lo stato lento e la posizione, che per i componenti sono due cose separate. */
export const PlayerStoreContesto = createContext<PlayerStore>(creaPlayerStore())

export const usePlayerStore = (): PlayerStore => useContext(PlayerStoreContesto)

/**
 * Un valore ricavato dalla posizione (20 aggiornamenti al secondo): il componente si ridisegna solo
 * quando cambia il valore, che dev'essere un numero, un testo o simili, non un oggetto nuovo a ogni chiamata.
 */
export function useDallaPosizione<T>(ricava: (posizione_s: number) => T): T {
  const store = usePlayerStore()
  return useSyncExternalStore(store.iscriviPosizione, () => ricava(store.posizione()))
}

/** La posizione nel brano in secondi: chi la usa si ridisegna a ogni messaggio. */
export const usePosizione = (): number => useDallaPosizione((p) => p)

/**
 * Stato del lettore dal WebSocket /ws, che si ricollega da solo se il server riparte.
 * `stato` non comprende la posizione e cambia solo quando cambia qualcos'altro; la posizione si
 * legge con `usePosizione` o `useDallaPosizione`, dentro `PlayerStoreContesto`.
 */
export function usePlayer(): { stato: StatoLento | null; collegato: boolean; store: PlayerStore } {
  const [store] = useState(creaPlayerStore)
  const stato = useSyncExternalStore(store.iscriviStato, store.stato)
  const [collegato, setCollegato] = useState(false)

  useEffect(() => {
    let socket: WebSocket | null = null
    let timer: number | undefined
    let chiuso = false

    const collega = () => {
      const protocollo = window.location.protocol === 'https:' ? 'wss' : 'ws'
      socket = new WebSocket(`${protocollo}://${window.location.host}/ws`)
      socket.onopen = () => setCollegato(true)
      socket.onmessage = (evento) => store.applica(JSON.parse(evento.data))
      socket.onclose = () => {
        setCollegato(false)
        if (!chiuso) timer = window.setTimeout(collega, RIPROVA_MS)
      }
    }

    api.lettore().then(store.applica).catch(() => setCollegato(false))
    collega()
    return () => {
      chiuso = true
      window.clearTimeout(timer)
      socket?.close()
    }
  }, [store])

  return { stato, collegato, store }
}
