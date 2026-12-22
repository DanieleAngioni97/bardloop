"""Punto d'ingresso dell'app impacchettata: apre la finestra, con il log in ~/Library/Logs."""

import sys

from lettore.desktop import main

if __name__ == "__main__":
    sys.exit(main())
