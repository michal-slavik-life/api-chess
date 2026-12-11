# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 Michal Slavik <michal@slavik.life>
"""Entry point for `python -m api_chess`."""

import sys


def main() -> int:
    """Create the Tk root window and run the application main loop."""
    try:
        import tkinter as tk
    except ImportError as exc:  # pragma: no cover
        print("API Chess requires tkinter, which is not available: %s" % exc,
              file=sys.stderr)
        return 1

    from api_chess.ui.app import ChessApp

    root = tk.Tk()
    ChessApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())