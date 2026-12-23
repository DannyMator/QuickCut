"""Entry point for the packaged app (PyInstaller needs a script, not `-m quickcut`)."""
import sys

from quickcut.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
