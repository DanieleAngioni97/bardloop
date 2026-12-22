type Props = {
  acceso: boolean
  azione: (nome: string, corpo?: unknown) => void
  /** La scorciatoia, scritta per il sistema in uso: finisce nel tooltip. */
  tasto?: string
}

/** Due frecce che si incrociano, come il casuale di Spotify e Tidal. */
function IconaCasuale() {
  return (
    <svg
      viewBox="0 0 20 20"
      width="18"
      height="18"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M3.5 5.5h2.2a3 3 0 0 1 2.4 1.2l3.8 5.6a3 3 0 0 0 2.4 1.2h2.2M14 3.5l2.5 2.5-2.5 2.5" />
      <path d="M3.5 14.5h2.2a3 3 0 0 0 2.4-1.2M11.9 7.7a3 3 0 0 1 2.4-1.2h2.2M14 11.5l2.5 2.5-2.5 2.5" />
    </svg>
  )
}

/** Acceso o spento: un clic cambia lo stato, come il pulsante della ripetizione. */
export function PulsanteCasuale({ acceso, azione, tasto }: Props) {
  const clic = acceso ? 'Disattiva la riproduzione casuale' : 'Attiva la riproduzione casuale'
  return (
    <button
      className="icona casuale"
      aria-label={acceso ? 'Riproduzione casuale accesa' : 'Riproduzione casuale spenta'}
      aria-pressed={acceso}
      title={tasto ? `${clic} (${tasto})` : clic}
      onClick={() => azione('casuale', { attivo: !acceso })}
    >
      <IconaCasuale />
    </button>
  )
}
