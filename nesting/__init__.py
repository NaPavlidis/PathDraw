"""Núcleo de encaixe (nesting) do Trace-Draw, em Python puro.

Não depende do CorelDRAW nem do Windows: dá para testar em qualquer máquina.
"""

from .encaixe import ErroEncaixe, encaixar, verificar
from .modelos import Colocacao, Peca, Resultado

__all__ = ["Peca", "Colocacao", "Resultado", "encaixar", "verificar", "ErroEncaixe"]
