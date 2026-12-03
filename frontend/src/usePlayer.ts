import { useEffect, useState } from 'react'
import { api, type StatoLettore } from './api'

const RIPROVA_MS = 1000

/** Stato del lettore dal WebSocket /ws, che si ricollega da solo se il server riparte. */
export function usePlayer(): { stato: StatoLettore | null; collegato: boolean } {
  const [stato, setStato] = useState<StatoLettore | null>(null)
  const [collegato, setCollegato] = useState(false)

  useEffect(() => {
    let socket: WebSocket | null = null
    let timer: number | undefined
    let chiuso = false

    const collega = () => {
      const protocollo = window.location.protocol === 'https:' ? 'wss' : 'ws'
      socket = new WebSocket(`${protocollo}://${window.location.host}/ws`)
      socket.onopen = () => setCollegato(true)
      socket.onmessage = (evento) => setStato(JSON.parse(evento.data) as StatoLettore)
      socket.onclose = () => {
        setCollegato(false)
        if (!chiuso) timer = window.setTimeout(collega, RIPROVA_MS)
      }
    }

    api.lettore().then(setStato).catch(() => setCollegato(false))
    collega()
    return () => {
      chiuso = true
      window.clearTimeout(timer)
      socket?.close()
    }
  }, [])

  return { stato, collegato }
}
