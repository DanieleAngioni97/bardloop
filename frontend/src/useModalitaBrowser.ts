import { useCallback, useEffect, useMemo, useState } from 'react'
import { avviaBattito, creaSessioneBrowser, esciDallApp, leggiToken, sonoNelBrowser } from './lib/modalita-browser'

const richiesta = (url: string, init?: RequestInit) => fetch(url, init)

/**
 * Su Linux l'app sta in una scheda del browser: qui parte il battito e nasce «Esci».
 * Nella finestra desktop (Mac, Windows) `esci` è null e il pulsante non compare.
 */
export function useModalitaBrowser(
  sporco: boolean,
  avviso: (testo: string) => void,
): { esci: (() => void) | null; chiusa: boolean } {
  const [nelBrowser, setNelBrowser] = useState(false)
  const [chiusa, setChiusa] = useState(false)
  const sessione = useMemo(
    () =>
      creaSessioneBrowser(
        richiesta,
        leggiToken(window.location.search, window.sessionStorage, () =>
          window.history.replaceState(null, '', window.location.pathname),
        ),
      ),
    [],
  )

  useEffect(() => {
    let annullato = false
    let ferma: (() => void) | undefined
    void sonoNelBrowser(richiesta).then((browser) => {
      if (annullato) return
      setNelBrowser(browser)
      if (browser) ferma = avviaBattito(sessione.battito)
    })
    return () => {
      annullato = true
      ferma?.()
    }
  }, [sessione])

  const esci = useCallback(() => {
    esciDallApp(sessione, { sporco, conferma: (domanda) => window.confirm(domanda) })
      .then((esito) => setChiusa(esito === 'chiusa'))
      .catch((e: Error) => avviso(e.message))
  }, [sessione, sporco, avviso])

  return { esci: nelBrowser ? esci : null, chiusa }
}
