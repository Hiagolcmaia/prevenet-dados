"""PreveNet · áreas dos bairros a partir do cadastro de endereços do Censo 2022 (IBGE CNEFE).

Para cada município: baixa o CSV do CNEFE, agrupa os endereços pelo bairro (DSC_LOCALIDADE) e desenha a área de
cada bairro como a "nuvem" dos seus endereços (une círculos de 40 m em volta de cada endereço, fecha os buracos
pequenos e simplifica). Grava dados/bairros/<código IBGE>.json no formato que o site lê e atualiza o index.json.

Não é a divisa legal da prefeitura: é onde estão os endereços que o IBGE registrou com aquele nome de bairro.

Uso:  python pipeline/bairros_ibge.py 3136702 3550308        (códigos IBGE)
      python pipeline/bairros_ibge.py --uf MG                  (todos os municípios de MG que ainda não têm arquivo)
      python pipeline/bairros_ibge.py --uf MG --forcar         (refaz todos de MG)
      python pipeline/bairros_ibge.py --indice                 (refaz o index.json a partir dos arquivos)
      python pipeline/bairros_ibge.py --uf SP --ate-minutos 320  (para de pegar municípios novos depois de 320 min;
                                                               rodar de novo continua de onde parou)
O GitHub Actions (bairros-brasil.yml) roda um --uf para cada estado em paralelo e depois o --indice.
O CNEFE é do Censo 2022: não muda todo mês. Rodar uma vez para o Brasil todo e depois só quando o IBGE publicar outro.
Precisa: pip install requests shapely numpy
"""
import io, json, math, os, re, sys, time, zipfile, csv
import requests
import numpy as np
from shapely.geometry import MultiPoint, Polygon, MultiPolygon
from shapely.ops import unary_union

BASE = 'https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/Censo_Demografico_2022/Arquivos_CNEFE/CSV/Municipio/'
UF = {'11': 'RO', '12': 'AC', '13': 'AM', '14': 'RR', '15': 'PA', '16': 'AP', '17': 'TO', '21': 'MA', '22': 'PI', '23': 'CE', '24': 'RN', '25': 'PB', '26': 'PE', '27': 'AL', '28': 'SE', '29': 'BA', '31': 'MG', '32': 'ES', '33': 'RJ', '35': 'SP', '41': 'PR', '42': 'SC', '43': 'RS', '50': 'MS', '51': 'MT', '52': 'GO', '53': 'DF'}
AL = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
AQUI = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(AQUI, '..', 'dados', 'bairros')
IBGE_API = 'https://servicodados.ibge.gov.br/api/v1/localidades/estados/%s/municipios'


def enc(nums):
    s = []
    for v in nums:
        v = -v * 2 - 1 if v < 0 else v * 2
        while v >= 32:
            s.append(AL[(v & 31) | 32]); v //= 32
        s.append(AL[v])
    return ''.join(s)


def cnefe_rows(code):
    uf = code[:2]
    pasta = BASE + uf + '_' + UF[uf] + '/'
    html = requests.get(pasta, timeout=60).text
    m = re.search(r'href="(' + code + r'_[^"]+\.zip)"', html)
    if not m:
        # município sem arquivo no CNEFE (ex.: criado depois do censo): pula só ele, o estado continua
        raise FileNotFoundError('não achei o arquivo do município ' + code)
    z = zipfile.ZipFile(io.BytesIO(requests.get(pasta + m.group(1), timeout=600).content))
    nome = [n for n in z.namelist() if n.lower().endswith('.csv')][0]
    with z.open(nome) as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8', errors='replace'), delimiter=';'):
            yield row


def bairro_shapes(pts, raio=40.0, max_vert=30):
    """pts: lista de (lon, lat). Devolve anéis (lon, lat) da área principal do bairro (até 3 pedaços)."""
    a = np.asarray(pts, dtype=float)
    lon0, lat0 = a[:, 0].mean(), a[:, 1].mean()
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540.0
    xy = np.column_stack(((a[:, 0] - lon0) * kx, (a[:, 1] - lat0) * ky))
    xy = np.unique(np.round(xy / 5) * 5, axis=0)  # endereços no mesmo lote contam uma vez
    area = unary_union(MultiPoint([tuple(p) for p in xy]).buffer(raio, 8)).buffer(-raio * 0.4, 8)
    partes = [area] if isinstance(area, Polygon) else list(getattr(area, 'geoms', []))
    if not partes:
        return []
    import shapely
    cont = [(int(shapely.contains_xy(g.buffer(1), xy[:, 0], xy[:, 1]).sum()), g) for g in partes]
    cont.sort(key=lambda t: -t[0])
    total = max(1, sum(c for c, _ in cont))
    aneis = []
    for i, (c, g) in enumerate(cont[:3]):
        if i and c < 0.2 * total:
            continue
        tol, s = 12.0, g.exterior.simplify(12.0)
        while len(s.coords) - 1 > max_vert and tol < 200:
            tol *= 1.35; s = g.exterior.simplify(tol)
        aneis.append([(lon0 + x / kx, lat0 + y / ky) for x, y in list(s.coords)[:-1]])
    return aneis


def municipio(code, nome_cidade):
    por = {}
    for r in cnefe_rows(code):
        try:
            if int(r.get('NV_GEO_COORD') or 9) > 3:
                continue
            lat, lon = float(r['LATITUDE']), float(r['LONGITUDE'])
        except (ValueError, KeyError):
            continue
        b = (r.get('DSC_LOCALIDADE') or '').strip()
        if b:
            por.setdefault(b, []).append((lon, lat))
    todos = [p for v in por.values() for p in v]
    o = [round(sum(p[0] for p in todos) / len(todos), 2), round(sum(p[1] for p in todos) / len(todos), 2)]
    saida = {'fonte': 'IBGE CNEFE 2022 (Censo Demográfico): nuvem de endereços por localidade', 'cidade': nome_cidade, 'o': o, 'b': {}}
    for b, pts in por.items():
        if len(pts) < 15:
            continue
        aneis = bairro_shapes(pts)
        cod = []
        for anel in aneis:
            px, py, nums = round(o[0] * 1e5), round(o[1] * 1e5), []
            for lon, lat in anel:
                X, Y = round(lon * 1e5), round(lat * 1e5)
                nums += [X - px, Y - py]; px, py = X, Y
            cod.append(enc(nums))
        if cod:
            saida['b'][b] = cod
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, code + '.json'), 'w', encoding='utf-8') as f:
        json.dump(saida, f, ensure_ascii=False, separators=(',', ':'))
    print(code, nome_cidade, len(saida['b']), 'bairros', flush=True)


def indice():
    """index.json = {código: "Cidade|UF"} de todos os arquivos que existem (seguro para rodar depois dos estados em paralelo)."""
    idx = {}
    for f in sorted(os.listdir(OUT)):
        m = re.match(r'^(\d{7})\.json$', f)
        if m:
            try: idx[m.group(1)] = json.load(open(os.path.join(OUT, f), encoding='utf-8')).get('cidade', m.group(1))
            except ValueError: print('arquivo ruim', f, file=sys.stderr)
    json.dump(idx, open(os.path.join(OUT, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    print('index.json:', len(idx), 'municípios')


def municipios_da_uf(uf):
    r = requests.get(IBGE_API % uf, timeout=120); r.raise_for_status()
    return [(str(m['id']), m['nome'] + '|' + uf) for m in r.json()]


if __name__ == '__main__':
    args = sys.argv[1:]
    os.makedirs(OUT, exist_ok=True)
    if args == ['--indice']:
        indice(); sys.exit(0)
    forcar = '--forcar' in args
    if '--uf' in args:
        uf = args[args.index('--uf') + 1].upper()
        lista = municipios_da_uf(uf)
    else:
        cods = [c for c in args if re.match(r'^\d{7}$', c)]
        nomes = {}
        for uf in sorted({UF.get(c[:2]) for c in cods if UF.get(c[:2])}):
            try: nomes.update(dict(municipios_da_uf(uf)))
            except Exception as e: print('sem nomes do IBGE para', uf, repr(e)[:120], file=sys.stderr)
        lista = [(c, nomes.get(c, c)) for c in cods]
    limite = time.time() + 60 * float(args[args.index('--ate-minutos') + 1]) if '--ate-minutos' in args else None
    feitos = falhas = faltam = 0
    for code, nome in lista:
        if not forcar and os.path.exists(os.path.join(OUT, code + '.json')):
            continue
        if limite and time.time() > limite:  # deixa tempo para o GitHub guardar o que já foi feito
            faltam += 1; continue
        try:
            municipio(code, nome); feitos += 1
        except Exception as e:  # um município ruim não para o estado inteiro
            falhas += 1; print('falhou', code, nome, repr(e)[:200], file=sys.stderr, flush=True)
    print('feitos', feitos, 'falhas', falhas, ('faltam %d: rode de novo para continuar' % faltam) if faltam else '')
    if '--uf' not in args:
        indice()
