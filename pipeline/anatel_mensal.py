"""PreveNet · provedores de cada cidade com os dados abertos da Anatel (todas as 5.570 cidades).

Baixa "Acessos de Banda Larga Fixa" (zip com CSVs por ano), pega o mês mais recente e o de 6 meses antes, e grava:
  dados/anatel/<UF>.json   (cidade -> provedores: participação, fibra, velocidade média, crescimento, selo, reclamações)
  dados/anatel/cidades.json, dados/anatel/index.json
Guarda até 15 provedores por cidade (antes eram 6: por isso a Zamix não aparecia em Juiz de Fora).

Selo de qualidade e reclamações mudam pouco: são mantidos dos arquivos atuais (mesma cidade e mesmo provedor) até
alguém ligar as fontes deles aqui (veja ROTEIRO.md). Nada é sobrescrito se o download ou a leitura falhar.

Uso:
  python pipeline/anatel_mensal.py                      (baixa da Anatel)
  python pipeline/anatel_mensal.py --zip arquivo.zip    (usa um zip já baixado)
  python pipeline/anatel_mensal.py --max-prov 15 --saida dados/anatel
Precisa: pip install requests pandas

ATENÇÃO (Claude Code): este script foi escrito sem acesso ao arquivo real da Anatel nesta sessão (o servidor bloqueava o
download). As colunas são achadas pelo nome, de forma tolerante. Rode uma vez, confira o resumo impresso e ajuste se
a Anatel tiver mudado algo. O teste com dados sintéticos está em tests/test_anatel_mensal.py.
"""
import argparse, collections, io, json, os, re, sys, unicodedata, zipfile
from conferir import REF_IBGE, Relatorio, codigo_ibge, ler_ref

URL = 'https://www.anatel.gov.br/dadosabertos/paineis_de_dados/acessos/acessos_banda_larga_fixa.zip'
FONTE = 'Anatel, dados abertos: Acessos de Banda Larga Fixa (todas as cidades), Selos de Qualidade e Reclamações (Anatel Consumidor)'
AQUI = os.path.dirname(os.path.abspath(__file__))
SAIDA = os.path.join(AQUI, '..', 'dados', 'anatel')

# nome da coluna (sem acento, minúsculo) -> campo
COLS = {
    'ano': 'ano', 'mes': 'mes', 'grupo economico': 'grupo', 'empresa': 'empresa', 'uf': 'uf', 'municipio': 'municipio',
    'codigo ibge municipio': 'ibge', 'codigo ibge': 'ibge', 'velocidade': 'vel', 'tecnologia': 'tec', 'meio de acesso': 'meio', 'acessos': 'acessos',
}


def norm(s):
    s = unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def num(s):
    try:
        return float(str(s).replace('.', '').replace(',', '.')) if re.search(r',\d+$', str(s)) else float(s)
    except (TypeError, ValueError):
        return 0.0


def baixar():
    import requests
    r = requests.get(URL, timeout=900)
    r.raise_for_status()
    return io.BytesIO(r.content)


def ler_csvs(zf, anos=None):
    """Gera (cabeçalho, linhas) de cada CSV do zip, só dos anos pedidos (pelo nome do arquivo)."""
    for nome in sorted(zf.namelist()):
        if not nome.lower().endswith('.csv'):
            continue
        ano = re.findall(r'(20\d\d)', nome)
        if anos and ano and int(ano[-1]) not in anos:
            continue
        with zf.open(nome) as fh:
            txt = io.TextIOWrapper(fh, encoding='utf-8-sig', errors='replace', newline='')
            head = txt.readline().rstrip('\r\n')
            sep = ';' if head.count(';') >= head.count(',') else ','
            cols = [COLS.get(norm(c)) for c in head.split(sep)]
            if 'acessos' not in cols or 'ibge' not in cols:
                print('pulando', nome, '(colunas inesperadas):', head[:160], file=sys.stderr)
                continue
            yield nome, cols, sep, txt


def nome_provedor(grupo, empresa):
    g = (grupo or '').strip()
    return g if g and norm(g) not in ('outros', 'nan', '') else (empresa or '').strip()


def processar(zf, max_prov):
    # 1ª passada: descobrir o mês mais recente
    meses = set()
    for nome, cols, sep, txt in ler_csvs(zf):
        ia, im = cols.index('ano'), cols.index('mes')
        for ln in txt:
            p = ln.rstrip('\r\n').split(sep)
            if len(p) > max(ia, im):
                try: meses.add((int(p[ia]), int(p[im])))
                except ValueError: pass
    if not meses:
        raise SystemExit('nenhum mês encontrado no zip')
    ult = max(meses)
    ant = (ult[0] - 1, ult[1] + 6) if ult[1] <= 6 else (ult[0], ult[1] - 6)
    print('mês mais recente', ult, 'comparando com', ant)
    acc = collections.defaultdict(float); fib = collections.defaultdict(float); vel = collections.defaultdict(float); acc6 = collections.defaultdict(float)
    cidade = {}
    for nome, cols, sep, txt in ler_csvs(zf, anos={ult[0], ant[0]}):
        ix = {c: i for i, c in enumerate(cols) if c}
        for ln in txt:
            p = ln.rstrip('\r\n').split(sep)
            if len(p) < len(cols):
                continue
            try: am = (int(p[ix['ano']]), int(p[ix['mes']]))
            except ValueError: continue
            if am != ult and am != ant:
                continue
            ib = re.sub(r'\D', '', p[ix['ibge']])[:7]
            if len(ib) != 7:
                continue
            prov = nome_provedor(p[ix['grupo']] if 'grupo' in ix else '', p[ix['empresa']] if 'empresa' in ix else '')
            a = num(p[ix['acessos']])
            if not prov or a <= 0:
                continue
            k = (ib, prov)
            if am == ant:
                acc6[k] += a; continue
            acc[k] += a
            meio = norm(p[ix['meio']]) if 'meio' in ix else ''
            tec = norm(p[ix['tec']]) if 'tec' in ix else ''
            if 'fibra' in meio or re.search(r'ftth|fttb|fttx|fibra', tec):
                fib[k] += a
            v = num(p[ix['vel']]) if 'vel' in ix else 0
            if 0 < v <= 2000:
                vel[k] += v * a
            if ib not in cidade:
                cidade[ib] = (p[ix['municipio']].strip().strip('"') if 'municipio' in ix else ib, p[ix['uf']].strip().upper() if 'uf' in ix else '')
    return ult, acc, fib, vel, acc6, cidade


def so_municipios(acc, cidade, ref=None):
    """Tira os códigos que não são município: a Anatel também conta acessos em áreas como as lagoas Mirim e dos
    Patos (4300001 e 4300002), que não estão na lista do IBGE. Usa o dígito verificador e o estado do código e, com a
    lista oficial (pipeline/referencia/municipios_ibge.json), a presença nela. Devolve os códigos tirados."""
    rel, fora = Relatorio(), []
    for ib in sorted(cidade):
        if not codigo_ibge(ib, rel, 'Anatel', cidade[ib][1] or None, ref):
            fora.append(ib)
    for ib in fora:
        del cidade[ib]
    for k in [k for k in acc if k[0] in fora]:
        del acc[k]
    if fora:
        print('fora (não são município do IBGE):', ', '.join(fora), file=sys.stderr)
    return fora


def montar(ult, acc, fib, vel, acc6, cidade, antigo, max_prov):
    por_cidade = collections.defaultdict(list)
    for (ib, prov), a in acc.items():
        por_cidade[ib].append((prov, a))
    saida = collections.defaultdict(dict)
    for ib, lst in por_cidade.items():
        nome, uf = cidade.get(ib, (ib, ''))
        if not uf:
            continue
        tot = sum(a for _, a in lst)
        fib_tot = sum(fib[(ib, p)] for p, _ in lst)
        old = antigo.get(ib)
        old_by = {}
        if old:
            for t in old['provs']:
                old_by[norm(t[0])] = t
        top = sorted(lst, key=lambda x: -x[1])[:max_prov]
        provs = []
        for prov, a in top:
            k = (ib, prov)
            a6 = acc6.get(k, 0)
            grow = 3001 if a6 <= 0 else max(-1000, min(3001, round((a - a6) / a6 * 1000)))
            o = old_by.get(norm(prov))
            provs.append([prov, round(a / tot * 1000), round(fib[k] / a * 100) if a else 0, round(vel[k] / a) if a and vel[k] else 0, grow,
                          o[5] if o else '', o[6] if o else 0, int(a), o[8] if o else -1, o[9] if o else ''])
        saida[uf][ib] = [nome, uf, int(tot), len(lst), round(fib_tot / tot * 100) if tot else 0, provs, old['recl_total'] if old else -1]
    return saida


def ler_antigo(pasta):
    """Selo e reclamações dos arquivos atuais, para não perder o que não vem deste zip."""
    out = {}
    if not os.path.isdir(pasta):
        return out
    for f in os.listdir(pasta):
        if not re.match(r'^[A-Z]{2}\.json$', f):
            continue
        d = json.load(open(os.path.join(pasta, f), encoding='utf-8'))
        for ib, r in d.get('c', {}).items():
            out[ib] = {'provs': [[d['p'][t[0]]] + t[1:] for t in r[5]], 'recl_total': r[6] if len(r) > 6 else -1}
    return out


def gravar(saida, mes, pasta):
    os.makedirs(pasta, exist_ok=True)
    idx = {}
    for uf, cities in sorted(saida.items()):
        nomes = sorted({t[0] for r in cities.values() for t in r[5]})
        pos = {n: i for i, n in enumerate(nomes)}
        out = {'fonte': FONTE, 'mes': mes, 'p': nomes, 'c': {}}
        for ib, r in sorted(cities.items()):
            out['c'][ib] = r[:5] + [[[pos[t[0]]] + t[1:] for t in r[5]]] + r[6:]
        with open(os.path.join(pasta, uf + '.json'), 'w', encoding='utf-8') as fh:
            fh.write(json.dumps(out, ensure_ascii=False, separators=(',', ':')))
        idx[uf] = len(cities)
    cid = sorted(([ib, r[0], uf] for uf, cs in saida.items() for ib, r in cs.items()), key=lambda x: (norm(x[1]), x[2]))
    with open(os.path.join(pasta, 'cidades.json'), 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(cid, ensure_ascii=False, separators=(',', ':')))
    with open(os.path.join(pasta, 'index.json'), 'w') as fh:
        json.dump({'mes': mes, 'ufs': idx, 'cidades': sum(idx.values())}, fh, separators=(',', ':'))
    return sum(idx.values())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--zip'); ap.add_argument('--saida', default=SAIDA); ap.add_argument('--max-prov', type=int, default=15)
    ap.add_argument('--ref', default=REF_IBGE, help='lista oficial de municípios do IBGE (se existir)')
    a = ap.parse_args(argv)
    zf = zipfile.ZipFile(open(a.zip, 'rb') if a.zip else baixar())
    ult, acc, fib, vel, acc6, cidade = processar(zf, a.max_prov)
    so_municipios(acc, cidade, ler_ref(a.ref))
    if len(cidade) < 1000 and not a.zip:
        raise SystemExit('poucas cidades (%d): algo mudou na Anatel; nada foi gravado' % len(cidade))
    saida = montar(ult, acc, fib, vel, acc6, cidade, ler_antigo(a.saida), a.max_prov)
    mes = '%04d-%02d' % ult
    n = gravar(saida, mes, a.saida)
    print('Anatel', mes, n, 'cidades, até', a.max_prov, 'provedores por cidade')


if __name__ == '__main__':
    main()
