export type Punto = { x: number; y: number }
type Misura = { larghezza: number; altezza: number }

const MARGINE = 8

/** Dove aprire una tendina al puntatore senza che esca dalla finestra, come nei menu di sistema. */
export function dentroLaFinestra(puntatore: Punto, menu: Misura, finestra: Misura): Punto {
  const asse = (punto: number, lato: number, limite: number) => {
    if (punto + lato <= limite - MARGINE) return punto
    if (punto - lato >= MARGINE) return punto - lato
    return Math.max(MARGINE, limite - MARGINE - lato)
  }
  return {
    x: asse(puntatore.x, menu.larghezza, finestra.larghezza),
    y: asse(puntatore.y, menu.altezza, finestra.altezza),
  }
}
