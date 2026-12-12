"""Start the frozen CLI with UTF-8 output on Windows pipes and files."""

import sys

from quincy_studio.cli import main


if __name__ == "__main__":
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
