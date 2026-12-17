import sys
from pathlib import Path

if sys.platform == "win32" and len(sys.argv) == 3 and sys.argv[1] == "--install-update":
    from typing_context.updates import install_after_delay

    install_after_delay(Path(sys.argv[2]))
    raise SystemExit(0)

from typing_context.app import main

raise SystemExit(main())
