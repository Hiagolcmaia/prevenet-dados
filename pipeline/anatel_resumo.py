"""PreveNet · Anatel somada por estado e no Brasil (os níveis estado e país da resposta "a melhor internet daqui").

Lê os arquivos por estado (dados/anatel/<UF>.json, gravados por anatel_mensal.py) e grava dados/anatel/resumo.json,
no mesmo formato de um arquivo de estado, para o site fazer a mesma conta da nota da cidade (anaBuild no app.js):

  {'fonte', 'mes', 'p': [nomes dos provedores],
   'c': {'MG': [nome, 'MG', conexões, provedores, % fibra, [provedores...], reclamações, conexões com reclamação, cidades],
         ..., 'BR': ['Brasil', 'BR', ...]}}

Cada provedor: [índice em p, participação em ‰, % fibra, Mbps médio dos planos, crescimento em 6 meses em ‰, '' (a
nota A a E é de cada cidade), 0, conexões, reclamações em 12 meses (-1 sem dado), '' (assuntos), pontos da nota de
qualidade (média das cidades com nota, 20 a 100, ou null), conexões das cidades com reclamação conhecida].

A conta, sem inventar nada:
  - somas de verdade: conexões e reclamações (só das cidades em que a reclamação é conhecida);
  - médias pesadas pelas conexões: fibra, Mbps dos planos e os pontos da nota de qualidade;
  - crescimento pela conta exata: conexões hoje / conexões de 6 meses atrás (cada cidade guarda o crescimento dela);
  - a participação é sobre o total de conexões das cidades (todas as empresas, não só as guardadas).
Cada cidade guarda os maiores provedores (até 15); os outros não entram na soma, mas o total da cidade conta inteiro.
Ficam os 30 provedores com mais conexões em cada estado e no Brasil.

Uso: python pipeline/anatel_resumo.py   (depois de anatel_mensal.py; a conferência confere que está em dia)
Só a biblioteca padrão do Python. Testes em tests/test_anatel_resumo.py.
"""
import argparse, json, os, re, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA = os.path.join(AQUI, '..', 'dados', 'anatel')
FONTE = 'Anatel, dados abertos de banda larga fixa, somando as cidades'
MAX_PROV = 30
SELO = {'A': 100, 'B': 80, 'C': 60, 'D': 40, 'E': 20}
NOMES_UF = {'AC': 'Acre', 'AL': 'Alagoas', 'AP': 'Amapá', 'AM': 'Amazonas', 'BA': 'Bahia', 'CE': 'Ceará', 'DF': 'Distrito Federal',
            'ES': 'Espírito Santo', 'GO': 'Goiás', 'MA': 'Maranhão', 'MT': 'Mato Grosso', 'MS': 'Mato Grosso do Sul', 'MG': 'Minas Gerais',
            'PA': 'Pará', 'PB': 'Paraíba', 'PR': 'Paraná', 'PE': 'Pernambuco', 'PI': 'Piauí', 'RJ': 'Rio de Janeiro', 'RN': 'Rio Grande do Norte',
            'RS': 'Rio Grande do Sul', 'RO': 'Rondônia', 'RR': 'Roraima', 'SC': 'Santa Catarina', 'SP': 'São Paulo', 'SE': 'Sergipe', 'TO': 'Tocantins'}


def somar(cidades, nome, uf):
    """cidades: linhas de cidade [nome, uf, total, provedores, fibra, provs, reclamações] com o nome do provedor no lugar do
    índice (provs: [nome, ‰, fibra, Mbps, crescimento ‰, nota, _, conexões, reclamações, assuntos]).
    Devolve a linha somada, ainda com os nomes (o índice entra na hora de gravar)."""
    tot = sum(r[2] for r in cidades)
    com_recl = [r for r in cidades if r[6] >= 0]
    by = {}
    for r in cidades:
        for t in r[5]:
            p, acc, grow = t[0], t[7], t[4]
            b = by.setdefault(p, {'acc': 0, 'fib': 0, 'vel': 0, 'vel_w': 0, 'antes': 0.0, 'selo': 0, 'selo_w': 0, 'rec': 0, 'acc_rec': 0})
            b['acc'] += acc
            b['fib'] += t[2] * acc
            if t[3] > 0:
                b['vel'] += t[3] * acc; b['vel_w'] += acc
            b['antes'] += acc / max(1 + grow / 1000.0, 0.001)   # conexões de 6 meses atrás (3001 é o teto: "mais que triplicou")
            if t[5] in SELO:
                b['selo'] += SELO[t[5]] * acc; b['selo_w'] += acc
            if t[8] >= 0:
                b['rec'] += t[8]; b['acc_rec'] += acc
    provs = []
    for p, b in sorted(by.items(), key=lambda kv: (-kv[1]['acc'], kv[0]))[:MAX_PROV]:
        acc = b['acc']
        grow = max(-1000, min(3001, round((acc / b['antes'] - 1) * 1000))) if b['antes'] > 0 else 3001
        provs.append([p, round(acc / tot * 1000) if tot else 0, round(b['fib'] / acc), round(b['vel'] / b['vel_w']) if b['vel_w'] else 0, grow,
                      '', 0, acc, b['rec'] if b['acc_rec'] else -1, '', round(b['selo'] / b['selo_w']) if b['selo_w'] else None, b['acc_rec']])
    return [nome, uf, tot, len(by), round(sum(r[4] * r[2] for r in cidades) / tot) if tot else 0, provs,
            sum(r[6] for r in com_recl) if com_recl else -1, sum(r[2] for r in com_recl), len(cidades)]


def ler_estados(pasta):
    """{UF: (mês, [linhas de cidade com o nome do provedor])} dos arquivos <UF>.json"""
    out = {}
    for f in sorted(os.listdir(pasta)):
        if not re.fullmatch(r'[A-Z]{2}\.json', f):
            continue
        with open(os.path.join(pasta, f), encoding='utf-8') as fh:
            d = json.load(fh)
        linhas = [r[:5] + [[[d['p'][t[0]]] + t[1:] for t in r[5]]] + r[6:7] for _, r in sorted(d['c'].items())]
        out[f[:2]] = (d['mes'], linhas)
    return out


def resumir(pasta):
    """o conteúdo de resumo.json (dict) a partir dos arquivos dos estados"""
    est = ler_estados(pasta)
    if not est:
        raise SystemExit('nenhum arquivo de estado em %s' % pasta)
    meses = {m for m, _ in est.values()}
    if len(meses) != 1:
        raise SystemExit('os estados estão em meses diferentes: %s' % ', '.join(sorted(meses)))
    linhas = {uf: somar(cid, NOMES_UF.get(uf, uf), uf) for uf, (_, cid) in est.items()}
    linhas['BR'] = somar([r for _, cid in est.values() for r in cid], 'Brasil', 'BR')
    nomes = sorted({t[0] for r in linhas.values() for t in r[5]})
    pos = {n: i for i, n in enumerate(nomes)}
    c = {k: r[:5] + [[[pos[t[0]]] + t[1:] for t in r[5]]] + r[6:] for k, r in sorted(linhas.items())}
    return {'fonte': FONTE, 'mes': meses.pop(), 'p': nomes, 'c': c}


def texto(d):
    return json.dumps(d, ensure_ascii=False, separators=(',', ':'))


def main(argv=None):
    ap = argparse.ArgumentParser(description='Soma a Anatel por estado e no Brasil (dados/anatel/resumo.json).')
    ap.add_argument('--pasta', default=PASTA)
    a = ap.parse_args(argv)
    d = resumir(a.pasta)
    with open(os.path.join(a.pasta, 'resumo.json'), 'w', encoding='utf-8') as fh:
        fh.write(texto(d))
    br = d['c']['BR']
    print('Anatel somada', d['mes'], '·', len(d['c']) - 1, 'estados e o Brasil ·', br[8], 'cidades,', br[2], 'conexões')
    return 0


if __name__ == '__main__':
    sys.exit(main())
