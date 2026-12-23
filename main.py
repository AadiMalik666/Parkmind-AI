"""ParkMind AI entry point.

Run on Windows (or macOS/Linux) with a normal Python 3.10+ install:

    python main.py

No third-party packages are required; the GUI uses Tkinter from the
standard library.  If Tkinter is missing, run the headless demo instead:

    python demo.py
"""

from parkmind.gui import run

if __name__ == "__main__":
    run()
