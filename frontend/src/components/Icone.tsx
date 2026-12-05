import type { ReactNode } from 'react'

/* Icone dell'editor della scheda: tratto 1,6 su 20×20, colore dal testo, come quelle della barra del lettore. */

type Props = { size?: number }

function Icona({ size = 18, children }: Props & { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 20 20"
      width={size}
      height={size}
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {children}
    </svg>
  )
}

export const IconaAscolta = (p: Props) => (
  <Icona {...p}>
    <path d="M6.5 4.5v11l9-5.5z" fill="currentColor" stroke="none" />
  </Icona>
)

/** Pausa: due barre piene, come il triangolo di Ascolta */
export const IconaPausa = (p: Props) => (
  <Icona {...p}>
    <rect x="5" y="4.5" width="3.6" height="11" rx="0.9" fill="currentColor" stroke="none" />
    <rect x="11.4" y="4.5" width="3.6" height="11" rx="0.9" fill="currentColor" stroke="none" />
  </Icona>
)

/** Ascolta dal cursore: il cursore tratteggiato e il triangolo che parte da lì. */
export const IconaAscoltaCursore = (p: Props) => (
  <Icona {...p}>
    <path d="M4 3v14" strokeDasharray="2 2.2" />
    <path d="M8 5.5v9l7-4.5z" fill="currentColor" stroke="none" />
  </Icona>
)

/** Nuova sezione: un segnaposto con il più. */
export const IconaNuovaSezione = (p: Props) => (
  <Icona {...p}>
    <path d="M5 17V3h7l-1.5 2.5L12 8H5" />
    <path d="M15 11v6M12 14h6" />
  </Icona>
)

/** Si ripete: due frecce in cerchio. */
export const IconaRipete = (p: Props) => (
  <Icona {...p}>
    <path d="M4 9a6 6 0 0 1 10.3-3.8L16 7" />
    <path d="M16 3.5V7h-3.5" />
    <path d="M16 11a6 6 0 0 1-10.3 3.8L4 13" />
    <path d="M4 16.5V13h3.5" />
  </Icona>
)

/** Prosegue: la freccia che passa oltre la fine della sezione. */
export const IconaProsegue = (p: Props) => (
  <Icona {...p}>
    <path d="M9 4v12" strokeDasharray="2 2.2" />
    <path d="M3 10h14M13.5 6.5 17 10l-3.5 3.5" />
  </Icona>
)

export const IconaElimina = (p: Props) => (
  <Icona {...p}>
    <path d="M4 6h12M8 6V4h4v2M5.5 6l.8 10h7.4l.8-10" />
  </Icona>
)

export const IconaChiudi = (p: Props) => (
  <Icona {...p}>
    <path d="M5 5l10 10M15 5 5 15" />
  </Icona>
)

/** Analizza: l'onda con una scintilla, cioè "propone dall'audio". */
export const IconaAnalizza = (p: Props) => (
  <Icona {...p}>
    <path d="M2 11h2l1.5-4 2 8 2-6 1.5 2H13" />
    <path d="M16 2.5v4M14 4.5h4" />
  </Icona>
)

/** Aggancio alle battute: una calamita. */
export const IconaAggancio = (p: Props) => (
  <Icona {...p}>
    <path d="M5 3v7a5 5 0 0 0 10 0V3h-3.5v7a1.5 1.5 0 0 1-3 0V3z" />
    <path d="M5 6.5h3.5M11.5 6.5H15" />
  </Icona>
)

/** Dissolvenza del salto: due onde che si incrociano. */
export const IconaSalto = (p: Props) => (
  <Icona {...p}>
    <path d="M2 5c6 0 10 10 16 10M2 15c6 0 10-10 16-10" />
  </Icona>
)

export const IconaAllontana = (p: Props) => (
  <Icona {...p}>
    <circle cx="8.5" cy="8.5" r="5" />
    <path d="M12.3 12.3 17 17M6.5 8.5h4" />
  </Icona>
)

export const IconaAvvicina = (p: Props) => (
  <Icona {...p}>
    <circle cx="8.5" cy="8.5" r="5" />
    <path d="M12.3 12.3 17 17M6.5 8.5h4M8.5 6.5v4" />
  </Icona>
)

/** Fine del brano: la bandiera a scacchi, ridotta a due quadri. */
export const IconaFine = (p: Props) => (
  <Icona {...p}>
    <path d="M5 17V3" />
    <path d="M5 3.5h10v7H5" />
    <rect x="5" y="3.5" width="5" height="3.5" fill="currentColor" stroke="none" opacity="0.55" />
    <rect x="10" y="7" width="5" height="3.5" fill="currentColor" stroke="none" opacity="0.55" />
  </Icona>
)

/** Metronomo: la piramide con l'asta inclinata. */
export const IconaMetronomo = (p: Props) => (
  <Icona {...p}>
    <path d="M7.5 3h5l3 14h-11z" />
    <path d="M5.5 13h9" />
    <path d="M10 13l4-8" />
  </Icona>
)

/** Apre un pannellino: la punta verso il basso. */
export const IconaApri = (p: Props) => (
  <Icona {...p}>
    <path d="M6.5 8.5l3.5 3.5 3.5-3.5" />
  </Icona>
)

/** Cambio netto: il gradino, contro le onde incrociate della dissolvenza. */
export const IconaNetto = (p: Props) => (
  <Icona {...p}>
    <path d="M2 15h8V5h8" />
  </Icona>
)

/** Griglia indietro di una battuta: due punte, come il riavvolgimento. */
export const IconaBattutaIndietro = (p: Props) => (
  <Icona {...p}>
    <path d="M10 5 5 10l5 5M15.5 5l-5 5 5 5" />
  </Icona>
)

/** Griglia indietro di un movimento: una punta sola. */
export const IconaMovimentoIndietro = (p: Props) => (
  <Icona {...p}>
    <path d="M12.5 5l-5 5 5 5" />
  </Icona>
)

export const IconaMovimentoAvanti = (p: Props) => (
  <Icona {...p}>
    <path d="M7.5 5l5 5-5 5" />
  </Icona>
)

export const IconaBattutaAvanti = (p: Props) => (
  <Icona {...p}>
    <path d="M10 5l5 5-5 5M4.5 5l5 5-5 5" />
  </Icona>
)

/** Registro delle azioni: l'orologio con la freccia che torna indietro. */
export const IconaRegistro = (p: Props) => (
  <Icona {...p}>
    <path d="M3.5 10a6.5 6.5 0 1 0 2-4.7" />
    <path d="M3 3.5v3.5h3.5" />
    <path d="M10 6.5V10l2.5 1.5" />
  </Icona>
)

/** Guida al tempo: un foglio con le righe delle ricette. */
export const IconaGuida = (p: Props) => (
  <Icona {...p}>
    <path d="M5 3h10v14H5z" />
    <path d="M8 7h4M8 10h4M8 13h2.5" />
  </Icona>
)

/** Impostazioni avanzate di una riga: due cursori. */
export const IconaAvanzate = (p: Props) => (
  <Icona {...p}>
    <path d="M3 6h14M3 14h14" />
    <circle cx="7" cy="6" r="1.8" fill="var(--asfalto)" />
    <circle cx="13" cy="14" r="1.8" fill="var(--asfalto)" />
  </Icona>
)
