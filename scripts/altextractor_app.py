"""Punkt wejścia dla PyInstaller (MioCanto.exe). Pliki przeciągnięte na ikonę trafiają do sys.argv."""
import multiprocessing
import sys

from altextractor.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
