"""Núcleo de encaixe (nesting) do Trace-Draw, em Python puro.

Não depende do CorelDRAW nem do Windows: dá para testar em qualquer máquina.
- encaixe.py / maxrects.py: v1, pelo retângulo envolvente (sem dependências).
- contorno.py: v2, pelo contorno real (precisa do shapely; sem ele,
  contorno.DISPONIVEL é False e quem chama usa a v1).
- geometria.py: achatamento de Bézier e montagem de contornos com furos.
"""

from .encaixe import ErroEncaixe, encaixar, verificar
from .modelos import Colocacao, Peca, Resultado

__all__ = ["Peca", "Colocacao", "Resultado", "encaixar", "verificar", "ErroEncaixe"]
