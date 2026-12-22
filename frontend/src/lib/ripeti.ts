/** La ripetizione del lettore, come nel regista: spenta, tutta la coda, il brano che suona. */
export type Ripeti = 'off' | 'queue' | 'track'

const GIRO: Record<Ripeti, Ripeti> = { off: 'queue', queue: 'track', track: 'off' }

const STATO: Record<Ripeti, string> = {
  off: 'Ripetizione spenta',
  queue: 'Ripeti la coda',
  track: 'Ripeti il brano',
}

/** Il clic sul pulsante gira in tondo, come su Spotify e Tidal. */
export function prossimaRipetizione(modo: Ripeti): Ripeti {
  return GIRO[modo]
}

/** Come sta il pulsante adesso (per chi non vede l'icona) e cosa farà il prossimo clic. */
export function testiRipetizione(modo: Ripeti): { stato: string; clic: string } {
  const prossima = GIRO[modo]
  return { stato: STATO[modo], clic: prossima === 'off' ? 'Non ripetere' : STATO[prossima] }
}
