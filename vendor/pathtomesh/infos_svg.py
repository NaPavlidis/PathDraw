# Trecho VENDORIZADO do PathToMesh (infos_svg.py) no commit
# 29c9a97e2cab4624869c5dec1773b0828feef5c1. Não editar aqui: para atualizar, copie de novo e troque o
# hash neste cabeçalho e em VERSAO. Só a tabela de materiais e a leitura das peças (o relatório de console
# do original ficou de fora). Tudo abaixo desta linha é igual ao original.
import re

# ==============================================================================
# DICIONÁRIO COMPLETO DE MATERIAIS
# ==============================================================================
MAPA_MATERIAIS = {
    '#ed3237': {'tipo': 'ACRILICO', 'nome_material': 'acrilico_padrão'},
    '#fff212': {'tipo': 'ACRILICO', 'nome_material': 'Acrilico_transparente'},
    '#d2ae6d': {'tipo': 'ACRILICO', 'nome_material': 'Acrilico_Dourado'},
    '#fefefe': {'tipo': 'MDF', 'nome_material': 'MDF_3mm'},
    '#e6e7e8': {'tipo': 'MDF', 'nome_material': 'MDF_6mm'},
    '#d2d3d5': {'tipo': 'MDF', 'nome_material': 'MDF_9mm'},
    '#373435': {'tipo': 'PLOTTER', 'nome_material': 'PLOTTER'},
    '#00afef': {'tipo': 'MDF_COSTAS', 'nome_material': 'MDF_Costas_3mm'},
    '#00a859': {'tipo': 'RESINA', 'nome_material': 'RESINA 3D'},
    '#f58634': {'tipo': 'BASE', 'nome_material': 'Base_3MM'},
    '#3e4095': {'tipo': 'BASE', 'nome_material': 'Base_6MM'},
    '#f7adaf': {'tipo': 'BASE', 'nome_material': 'Base_9MM'},
    '#84716b': {'tipo': 'BASE', 'nome_material': 'Base_12MM'},
    '#ec268f': {'tipo': 'ADESIVO', 'nome_material': 'Adesivo_Padrao'},
    '#9d98ca': {'tipo': 'ACRILICO_GRAVADO', 'nome_material': 'Acrilico_Gravado'}
}


TAGS_PECAS = ['path', 'rect', 'circle', 'ellipse', 'polygon', 'polyline', 'line']
TAGS_DESCARTADAS = ['clipPath', 'mask']


def normalizar_cor(cor):
    # Mesma normalização do blender_engine: minúsculas, sem aspas/espaços e #abc vira #aabbcc
    if not cor or cor == 'none':
        return ''
    cor_limpa = cor.replace('"', '').replace("'", "").replace('\n', '').replace(' ', '').lower()
    if len(cor_limpa) == 4 and cor_limpa.startswith('#'):
        cor_limpa = f"#{cor_limpa[1]*2}{cor_limpa[2]*2}{cor_limpa[3]*2}"
    return cor_limpa


def obter_cor_contorno(elem):
    # Lê o contorno do mesmo jeito que o blender_engine (atributo stroke e style; sem CSS de classe)
    stroke = elem.attrib.get('stroke', None)
    style = elem.attrib.get('style', '')
    if style:
        m = re.search(r'stroke:\s*([^;]+)', style)
        if m and m.group(1) != 'none': stroke = m.group(1).strip()
    return normalizar_cor(stroke)


def identificar_material(cor_contorno):
    # Só vale a cor de contorno EXATA da tabela; qualquer outra é descartada pelo motor
    if not cor_contorno:
        return None
    return MAPA_MATERIAIS.get(cor_contorno)


def listar_pecas_svg(root):
    # Percorre as peças como o motor: o que está dentro de clipPath/mask é removido e não conta
    pecas = []
    def visitar(elem):
        for filho in list(elem):
            tag = filho.tag.split('}')[-1]
            if tag in TAGS_DESCARTADAS:
                continue
            if tag in TAGS_PECAS:
                pecas.append((tag, filho))
            visitar(filho)
    visitar(root)
    return pecas


ATRIBUTOS_GEOMETRIA = ('d', 'points', 'x', 'y', 'width', 'height', 'cx', 'cy', 'r', 'rx', 'ry',
                       'x1', 'y1', 'x2', 'y2', 'transform')


def chave_geometria(tag, elem):
    # Duas peças com a mesma chave são o mesmo objeto (o Corel exporta preenchimento e contorno
    # separados). None: sem geometria, não há como ter gêmeo
    atributos = tuple((a, elem.attrib[a]) for a in ATRIBUTOS_GEOMETRIA if a in elem.attrib)
    if all(a == 'transform' for a, _ in atributos):
        return None
    return (tag, atributos)
