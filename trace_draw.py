"""Nome antigo do PathDraw (era Trace-Draw). Só chama o pathdraw.py, para atalhos e comandos antigos
continuarem funcionando. Use o pathdraw.py."""

import sys

from pathdraw import *  # noqa: F401,F403  (quem importava trace_draw continua achando tudo)
from pathdraw import main

if __name__ == "__main__":
    sys.exit(main())
