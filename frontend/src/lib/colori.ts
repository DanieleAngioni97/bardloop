/**
 * Il tema «Personale»: dall'utente arrivano tre colori (fondo, primario, secondario), da qui si
 * ricavano gli altri token (regole in docs/ricerche/temi.md §4, con i fondi chiari di
 * docs/decisioni.md). Funzioni pure: OKLCH ↔ sRGB e il contrasto WCAG sono scritti qui, senza
 * librerie, perché il CSS sa ricavare un colore ma non sa verificarne la leggibilità.
 */

export type Oklch = { l: number; c: number; h: number }
export type ColoriPersonali = { fondo: string; primario: string; secondario: string }
export type TemaDerivato = {
  /** i token del contratto dei temi, tutti esadecimali `#rrggbb` */
  token: Record<string, string>
  /** fondo chiaro: il tema dichiara `color-scheme: light` */
  chiaro: boolean
  /** cose da dire all'utente (tinte troppo vicine) */
  avvisi: string[]
}

// ——— sRGB, OKLab, OKLCH (Björn Ottosson, https://bottosson.github.io/posts/oklab/) ———

const aLineare = (v: number) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
const daLineare = (v: number) => (v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055)

function canali(hex: string): [number, number, number] {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255) as [number, number, number]
}

/** Luminanza relativa WCAG di un `#rrggbb`. */
function luminanza(hex: string): number {
  const [r, g, b] = canali(hex).map(aLineare)
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** Rapporto di contrasto WCAG 2.x tra due colori `#rrggbb`, da 1 a 21. */
export function contrasto(a: string, b: string): number {
  const [chiaro, scuro] = [luminanza(a), luminanza(b)].sort((x, y) => y - x)
  return (chiaro + 0.05) / (scuro + 0.05)
}

export function esadecimaleInOklch(hex: string): Oklch {
  const [r, g, b] = canali(hex).map(aLineare)
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s
  return { l: L, c: Math.hypot(A, B), h: ((Math.atan2(B, A) * 180) / Math.PI + 360) % 360 }
}

function oklchInLineare({ l, c, h }: Oklch): [number, number, number] {
  const A = c * Math.cos((h * Math.PI) / 180)
  const B = c * Math.sin((h * Math.PI) / 180)
  const lp = (l + 0.3963377774 * A + 0.2158037573 * B) ** 3
  const mp = (l - 0.1055613458 * A - 0.0638541728 * B) ** 3
  const sp = (l - 0.0894841775 * A - 1.291485548 * B) ** 3
  return [
    4.0767416621 * lp - 3.3077115913 * mp + 0.2309699292 * sp,
    -1.2684380046 * lp + 2.6097574011 * mp - 0.3413193965 * sp,
    -0.0041960863 * lp - 0.7034186147 * mp + 1.707614701 * sp,
  ]
}

const dentroLaGamma = (rgb: number[]) => rgb.every((v) => v >= -0.0005 && v <= 1.0005)

/** `#rrggbb` per un colore OKLCH; se esce dall'sRGB perde saturazione, non luminosità né tinta. */
export function oklchInEsadecimale({ l, c, h }: Oklch): string {
  const luce = Math.min(1, Math.max(0, l))
  let croma = Math.max(0, c)
  if (!dentroLaGamma(oklchInLineare({ l: luce, c: croma, h }))) {
    let [basso, alto] = [0, croma]
    for (let i = 0; i < 24; i++) {
      const medio = (basso + alto) / 2
      if (dentroLaGamma(oklchInLineare({ l: luce, c: medio, h }))) basso = medio
      else alto = medio
    }
    croma = basso
  }
  return (
    '#' +
    oklchInLineare({ l: luce, c: croma, h })
      .map((v) =>
        Math.round(Math.min(1, Math.max(0, daLineare(Math.min(1, Math.max(0, v))))) * 255)
          .toString(16)
          .padStart(2, '0'),
      )
      .join('')
  )
}

// ——— derivazione ———

const SENZA_TINTA = 0.004
const CRESCENTE = 1
const DECRESCENTE = -1

/** Tinta più vicina tra due, in gradi, da 0 a 180. */
function distanzaTinta(a: number, b: number): number {
  const d = Math.abs(a - b) % 360
  return d > 180 ? 360 - d : d
}

const limita = (v: number, min: number, max: number) => Math.min(max, Math.max(min, v))

/** Come `color-mix(in oklch, a peso%, b)`: luminosità e croma in media, tinta sull'arco più corto. */
function mescola(a: Oklch, b: Oklch, peso: number): Oklch {
  const hA = a.c < 1e-4 ? b.h : a.h
  const hB = b.c < 1e-4 ? a.h : b.h
  let delta = hB - hA
  if (delta > 180) delta -= 360
  if (delta < -180) delta += 360
  return {
    l: a.l * peso + b.l * (1 - peso),
    c: a.c * peso + b.c * (1 - peso),
    h: (hA + delta * (1 - peso) + 360) % 360,
  }
}

/**
 * Porta la luminosità di `colore` a passi di 0,01 nella direzione indicata finché `basta` è vera;
 * un colore già a posto resta esattamente quello scelto.
 */
function finoAlContrasto(
  scelto: string | null,
  colore: Oklch,
  direzione: number,
  basta: (hex: string) => boolean,
): string {
  if (scelto && basta(scelto)) return scelto
  let l = colore.l
  for (;;) {
    const hex = oklchInEsadecimale({ ...colore, l })
    if (basta(hex) || l <= 0 || l >= 1) return hex
    l = limita(l + direzione * 0.01, 0, 1)
  }
}

/** Dai tre colori scelti a tutti i token del tema. */
export function derivaTema({ fondo, primario, secondario }: ColoriPersonali): TemaDerivato {
  const f = esadecimaleInOklch(fondo)
  // due intervalli: fondo scuro (L 0,12–0,25) o chiaro (0,92–0,98); sul chiaro le superfici
  // «salgono» scurendo e gli accenti si scuriscono
  const chiaro = f.l >= 0.6
  const l0 = chiaro ? limita(f.l, 0.92, 0.98) : limita(f.l, 0.12, 0.25)
  const c0 = Math.min(f.c, 0.05)
  const h = f.h
  const verso = chiaro ? DECRESCENTE : CRESCENTE
  const tinta = f.c < SENZA_TINTA ? 0 : 1 // un fondo grigio dà testi grigi, non di una tinta a caso

  const superficie = (scarto: number) => oklchInEsadecimale({ l: l0 + verso * scarto, c: c0, h })
  const notte = l0 === f.l && c0 === f.c ? fondo : superficie(0)
  const asfaltoAlto = superficie(0.08)
  const testo = oklchInEsadecimale({ l: chiaro ? 0.24 : 0.94, c: 0.015 * tinta, h })
  const sulFondo = (minimo: number) => (hex: string) => contrasto(hex, notte) >= minimo
  const suiPannelli = (minimo: number) => (hex: string) => contrasto(hex, asfaltoAlto) >= minimo
  const notteOklch = esadecimaleInOklch(notte)

  const token: Record<string, string> = {
    '--notte': notte,
    '--asfalto': superficie(0.04),
    '--asfalto-alto': asfaltoAlto,
    '--linea': superficie(0.12),
    '--linea-forte': finoAlContrasto(null, { l: l0 + verso * 0.28, c: c0, h }, verso, sulFondo(3)),
    '--onda': finoAlContrasto(null, { l: chiaro ? 0.55 : 0.62, c: (c0 + 0.02) * tinta, h }, verso, sulFondo(3)),
    '--testo': testo,
    '--tenue': finoAlContrasto(null, { l: chiaro ? 0.45 : 0.72, c: 0.03 * tinta, h }, verso, suiPannelli(4.5)),
  }

  // sulla carta chiara un'ombra nera pesa: un bruno della tinta del fondo (la forza la abbassa il CSS)
  if (chiaro) token['--ombra'] = oklchInEsadecimale({ l: 0.25, c: c0, h })

  // gli accenti si leggono come testo sui pannelli e sul loro tono scuro (il fondo dei pulsanti attivi)
  const accento = (nome: 'ciano' | 'ambra', scelto: string) => {
    const colore = esadecimaleInOklch(scelto)
    const scuroDi = (hex: string) => oklchInEsadecimale(mescola(esadecimaleInOklch(hex), notteOklch, 0.22))
    const hex = finoAlContrasto(
      scelto,
      colore,
      verso,
      (candidato) => contrasto(candidato, asfaltoAlto) >= 4.5 && contrasto(candidato, scuroDi(candidato)) >= 4.5,
    )
    token[`--${nome}`] = hex
    token[`--${nome}-scuro`] = scuroDi(hex)
  }
  accento('ciano', primario)
  accento('ambra', secondario)

  // l'errore è corallo; se un accento è già rosso si sposta verso il magenta, per non confondersi
  const tintaPrimario = esadecimaleInOklch(primario)
  const tintaSecondario = esadecimaleInOklch(secondario)
  const vicinoAlRosso = (c: Oklch) => c.c > 0.04 && distanzaTinta(c.h, 25) <= 20
  const tintaErrore = vicinoAlRosso(tintaPrimario) || vicinoAlRosso(tintaSecondario) ? 350 : 22
  token['--errore'] = finoAlContrasto(
    null,
    { l: chiaro ? 0.52 : 0.72, c: 0.18, h: tintaErrore },
    verso,
    suiPannelli(4.5),
  )

  const avvisi: string[] = []
  const cromatico = (c: Oklch) => c.c >= 0.03
  const vicini = distanzaTinta(tintaPrimario.h, tintaSecondario.h) < 40
  if (cromatico(tintaPrimario) && cromatico(tintaSecondario) && vicini) {
    avvisi.push(
      'Primario e secondario hanno una tinta troppo simile: sul lettore si distinguono poco. Prova due colori più lontani.',
    )
  }
  return { token, chiaro, avvisi }
}

/** Il CSS del tema: la dichiarazione di `color-scheme` e i token sotto `[data-tema="personale"]`. */
export function cssTemaPersonale({ token, chiaro }: TemaDerivato): string {
  const righe = [
    `color-scheme: ${chiaro ? 'light' : 'dark'}`,
    ...(chiaro ? ['--ombra-forza: 0.45'] : []),
    ...Object.entries(token).map(([k, v]) => `${k}: ${v}`),
  ]
  return `[data-tema="personale"] {\n${righe.map((r) => `  ${r};`).join('\n')}\n}\n`
}
