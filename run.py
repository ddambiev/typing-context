import sys
from pathlib import Path

if sys.platform == "win32" and len(sys.argv) in (3, 4) and sys.argv[1] == "--install-update":
    from typing_context.updates import install_after_delay

    parent_pid = int(sys.argv[3]) if len(sys.argv) == 4 else None
    install_after_delay(Path(sys.argv[2]), parent_pid)
    raise SystemExit(0)

from typing_context.app import main

raise SystemExit(main())
