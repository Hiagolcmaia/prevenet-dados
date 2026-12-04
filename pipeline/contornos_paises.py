"""PreveNet · contorno de cada país (reserva do site), a partir do Natural Earth.

O site marca o país do pino com o contorno que o OpenStreetMap devolve (Nominatim). Onde ele não devolve (na conferência
de 04/12/2026: Azerbaijão e Palestina) ou quando o serviço está fora do ar, o site usa este arquivo de reserva.

Fonte: Natural Earth, "Admin 0 - Countries", escala 1:50 milhões (versão fixa abaixo). Os dados do Natural Earth são de
domínio público (https://www.naturalearthdata.com/about/terms-of-use/): podem ser usados, mudados e publicados, inclusive
para fins comerciais, sem pedir licença.

Grava dados/paises/contornos/<código do país>.json (um FeatureCollection por país, com o nome em português, o código ISO
3166-1 e a fonte), com as coordenadas arredondadas em 3 casas (uns 100 m, bem menos que o detalhe da escala 1:50 milhões).
Os países do Natural Earth sem código ISO (Somalilândia, Chipre do Norte, a geleira de Siachen) ficam de fora.

Uso:
  python pipeline/contornos_paises.py                       baixa o Natural Earth e grava em dados/paises/contornos/
  python pipeline/contornos_paises.py --ne arquivo.geojson  usa um arquivo já baixado
  python pipeline/contornos_paises.py --copia ../prevenet/site/data/paises/contornos   grava também uma cópia
Só a biblioteca padrão do Python. Conferido por pipeline/conferir.py (fonte "paises") e tests/test_contornos_paises.py.
"""
import argparse, json, os, re, shutil, sys, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
SAIDA = os.path.join(AQUI, '..', 'dados', 'paises', 'contornos')
VERSAO = 'v5.1.2'
URL = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/%s/geojson/ne_50m_admin_0_countries.geojson' % VERSAO
FONTE = 'Natural Earth 1:50m Admin 0 Countries %s (domínio público)' % VERSAO
CASAS = 3


def baixar(url=URL):
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.loads(r.read().decode('utf-8'))


def anel(r):
    """arredonda, tira pontos repetidos seguidos e fecha o anel; None se sobrar menos de 4 pontos"""
    out = []
    for c in r:
        p = [round(float(c[0]), CASAS), round(float(c[1]), CASAS)]
        if not out or p != out[-1]:
            out.append(p)
    if out and out[0] != out[-1]:
        out.append(out[0])
    return out if len(out) >= 4 else None


def poligonos(g):
    """a geometria como lista de polígonos (cada um, lista de anéis), já limpos"""
    ps = [g['coordinates']] if g['type'] == 'Polygon' else g['coordinates'] if g['type'] == 'MultiPolygon' else []
    out = []
    for p in ps:
        aneis = [a for a in (anel(r) for r in p) if a]
        if aneis and len(aneis[0]) >= 4:
            out.append(aneis)
    return out


def codigo(pr):
    """o código ISO 3166-1 de duas letras (ISO_A2_EH corrige os que o Natural Earth marca -99, como França e Noruega)"""
    for k in ('ISO_A2_EH', 'ISO_A2'):
        v = str(pr.get(k) or '').upper()
        if re.fullmatch(r'[A-Z]{2}', v):
            return v
    return ''


def montar(ne):
    """{código: FeatureCollection}; cada parte do Natural Earth com o mesmo código vira um Feature do país"""
    paises = {}
    for f in ne.get('features') or []:
        pr, g = f.get('properties') or {}, f.get('geometry')
        cc = codigo(pr)
        if not cc or not g:
            continue
        ps = poligonos(g)
        if not ps:
            continue
        nome = pr.get('NAME_PT') or pr.get('NAME') or pr.get('ADMIN') or cc
        geo = {'type': 'Polygon', 'coordinates': ps[0]} if len(ps) == 1 else {'type': 'MultiPolygon', 'coordinates': ps}
        fc = paises.setdefault(cc, {'type': 'FeatureCollection', 'fonte': FONTE, 'features': []})
        fc['features'].append({'type': 'Feature', 'properties': {'name': nome, 'cc': cc, 'parte': pr.get('ADMIN') or nome}, 'geometry': geo})
    return paises


def gravar(paises, pasta):
    os.makedirs(pasta, exist_ok=True)
    for arq in os.listdir(pasta):
        if re.fullmatch(r'[A-Z]{2}\.json', arq) and arq[:2] not in paises:
            os.remove(os.path.join(pasta, arq))
    total = 0
    for cc, fc in sorted(paises.items()):
        txt = json.dumps(fc, ensure_ascii=False, separators=(',', ':'))
        with open(os.path.join(pasta, cc + '.json'), 'w', encoding='utf-8') as fh:
            fh.write(txt)
        total += len(txt.encode('utf-8'))
    return total


def main(argv=None):
    ap = argparse.ArgumentParser(description='Contorno de cada país (Natural Earth, domínio público).')
    ap.add_argument('--ne', help='arquivo do Natural Earth já baixado (GeoJSON)')
    ap.add_argument('--copia', help='pasta onde gravar uma cópia (a reserva do site)')
    a = ap.parse_args(argv)
    ne = json.load(open(a.ne, encoding='utf-8')) if a.ne else baixar()
    paises = montar(ne)
    if len(paises) < 200:
        print('o Natural Earth veio com só %d países: parece arquivo quebrado, nada foi gravado' % len(paises))
        return 1
    total = gravar(paises, SAIDA)
    if a.copia:
        shutil.rmtree(a.copia, ignore_errors=True)
        shutil.copytree(SAIDA, a.copia)
    print('%d países, %.0f KB -> %s%s' % (len(paises), total / 1024, os.path.normpath(SAIDA), (' e ' + a.copia) if a.copia else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
