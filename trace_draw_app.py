"""Nome antigo do programa PathDraw (era Trace-Draw). Só chama o pathdraw_app.py: um launcher de
antes da troca de nome (que ainda não se reiniciou depois da atualização) abre este arquivo."""

import pathdraw_app
from pathdraw_app import *  # noqa: F401,F403

if __name__ == "__main__":
    pathdraw_app.main()
