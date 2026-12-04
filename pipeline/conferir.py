"""PreveNet · confere os dados antes de publicar (regra "dado sem erro", seção C2 do pedido de 29/11/2026).

Cada fonte passa por quatro conferências antes de ir para o ar:
  1. formato: as colunas e os tipos que o site espera ler;
  2. faixas possíveis: velocidade e ping não negativos, porcentagens entre 0 e 100, datas plausíveis, amostra mínima;
  3. códigos que batem com a base oficial: o código de município do IBGE (dígito verificador, estado certo e, com a
     lista oficial em pipeline/referencia/municipios_ibge.json, a presença nela);
  4. contagem comparada com a versão publicada: se cair muito de uma vez, para e não publica.
Um erro para tudo (código de saída 1: o workflow não grava nada e o GitHub avisa por e-mail). Um aviso só aparece no
resumo (por exemplo, a Anatel ainda não publicou o mês novo, ou um dado está ficando velho).

Uso:
  python pipeline/conferir.py                        confere dados/ como está
  python pipeline/conferir.py --antes /tmp/antes     e compara com a versão anterior (cópia de dados/ feita antes)
  python pipeline/conferir.py --so anatel,mlab       só essas fontes (anatel, mlab, bairros, provedores, paises; paises inclui
                                                     o contorno de reserva de cada país)
  python pipeline/conferir.py --baixar-ibge          atualiza a lista oficial de municípios pela API do IBGE
Sem internet e sem dependências: só a biblioteca padrão do Python. Testes em tests/test_conferir.py.
"""
import argparse, json, os, re, sys, unicodedata
from datetime import date

AQUI = os.path.dirname(os.path.abspath(__file__))
DADOS = os.path.join(AQUI, '..', 'dados')
REF_IBGE = os.path.join(AQUI, 'referencia', 'municipios_ibge.json')
IBGE_API = 'https://servicodados.ibge.gov.br/api/v1/localidades/municipios'
FONTES = ('anatel', 'mlab', 'bairros', 'provedores', 'paises')

UF = {'11': 'RO', '12': 'AC', '13': 'AM', '14': 'RR', '15': 'PA', '16': 'AP', '17': 'TO', '21': 'MA', '22': 'PI', '23': 'CE',
      '24': 'RN', '25': 'PB', '26': 'PE', '27': 'AL', '28': 'SE', '29': 'BA', '31': 'MG', '32': 'ES', '33': 'RJ', '35': 'SP',
      '41': 'PR', '42': 'SC', '43': 'RS', '50': 'MS', '51': 'MT', '52': 'GO', '53': 'DF'}
SIGLAS = set(UF.values())
# Municípios cujo código não segue o dígito verificador (o IBGE manteve códigos antigos); valem assim mesmo.
DV_EXCECOES = {'2201919', '2201988', '2202251', '2611533', '3117836', '3152131', '4305871', '5203939', '5203962'}

# Quanto cada contagem pode cair de uma versão para a outra antes de parar (fração da versão publicada).
QUEDA_MAX = {
    'anatel_cidades': 0.02,      # municípios não somem: 2% a menos já é sinal de arquivo quebrado
    'anatel_uf': 0.10,           # um estado inteiro perdendo 10% das cidades
    'mlab_br_cidades': 0.30,     # cidades do Brasil com redes de 30+ testes (varia com o volume de testes do mês)
    'mlab_br_testes': 0.50,      # soma dos testes no Brasil
    'mlab_paises': 0.15,         # países com pelo menos uma rede de 100+ testes
    'mlab_paises_cidades': 0.20, # países com arquivo de cidades
    'bairros': 0.01,             # os bairros do Censo não mudam: 1% a menos é erro
    'paises_contornos': 0.02,    # os países do Natural Earth quase nunca mudam
}
VEL_MAX = 20000      # Mbps: acima de 20 Gbps não é medição de internet de casa
VEL_ANATEL_MAX = 2000  # Mbps: o pipeline da Anatel só usa planos de até 2 Gbps na média
PING_MAX = 5000      # ms
MIN_MLAB_CIDADE, MIN_MLAB_PAIS = 30, 100
MES_MIN = (2019, 1)
VELHO_MESES = {'Anatel': 6, 'M-Lab': 3}   # depois disso o dado ganha aviso de velho (o site também avisa)
BRASIL = (-74.5, -34.5, -28.0, 6.0)       # oeste, sul, leste, norte (com Fernando de Noronha e Trindade)
AL = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
AL_IX = {c: i for i, c in enumerate(AL)}


def norm(s):
    s = unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def inteiro(v):
    return isinstance(v, int) and not isinstance(v, bool)


def numero(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)) and v == v   # v == v: não é NaN


class Relatorio:
    """Junta erros, avisos e o que deu certo; cada tipo de erro aparece no máximo 5 vezes (o resto vira contagem)."""
    MAX_POR_TIPO = 5

    def __init__(self):
        self.erros, self.avisos, self.oks, self._n = [], [], [], {}

    def erro(self, fonte, msg, tipo=None):
        k = (fonte, tipo or msg)
        self._n[k] = self._n.get(k, 0) + 1
        if self._n[k] <= self.MAX_POR_TIPO:
            self.erros.append((fonte, msg))
        elif self._n[k] == self.MAX_POR_TIPO + 1:
            self.erros.append((fonte, '… e mais erros do mesmo tipo (%s)' % (tipo or 'repetido')))

    def aviso(self, fonte, msg):
        self.avisos.append((fonte, msg))

    def ok(self, fonte, msg):
        self.oks.append((fonte, msg))

    def texto(self):
        out = []
        for titulo, lista, marca in (('Erros (nada é publicado)', self.erros, 'ERRO'), ('Avisos', self.avisos, 'aviso'), ('Conferido', self.oks, 'ok')):
            if lista:
                out.append('## ' + titulo)
                out += ['- %s · %s: %s' % (marca, f, m) for f, m in lista]
        return '\n'.join(out) + '\n'


def ler_json(caminho, rel, fonte):
    try:
        with open(caminho, encoding='utf-8') as fh:
            return json.load(fh)
    except FileNotFoundError:
        rel.erro(fonte, 'falta o arquivo %s' % os.path.basename(caminho), 'arquivo faltando')
    except ValueError as e:
        rel.erro(fonte, '%s não é um JSON válido (%s)' % (os.path.basename(caminho), str(e)[:80]), 'json inválido')
    return None


def mes_valido(mes, rel, fonte, onde, hoje=None):
    """'AAAA-MM' entre 2019-01 e o mês atual; devolve (ano, mês) ou None. Avisa se estiver velho."""
    m = re.fullmatch(r'(\d{4})-(\d{2})', str(mes or ''))
    if not m or not 1 <= int(m.group(2)) <= 12:
        rel.erro(fonte, '%s: mês "%s" fora do formato AAAA-MM' % (onde, mes), 'mês inválido')
        return None
    am = (int(m.group(1)), int(m.group(2)))
    hoje = hoje or date.today()
    if am < MES_MIN or am > (hoje.year, hoje.month):
        rel.erro(fonte, '%s: mês %s impossível (antes de 2019 ou no futuro)' % (onde, mes), 'mês impossível')
        return None
    return am


def meses_entre(a, b):
    return (b[0] - a[0]) * 12 + b[1] - a[1]


def codigo_ibge(ib, rel, fonte, uf=None, ref=None):
    """Código de município do IBGE: 7 números, estado certo, dígito verificador e (com a lista oficial) presença nela."""
    if not re.fullmatch(r'\d{7}', str(ib)):
        rel.erro(fonte, 'código de município "%s" não tem 7 números' % ib, 'código do IBGE')
        return False
    sig = UF.get(ib[:2])
    if not sig:
        rel.erro(fonte, 'código %s começa com um estado que não existe (%s)' % (ib, ib[:2]), 'código do IBGE')
        return False
    if uf and sig != uf:
        rel.erro(fonte, 'código %s é de %s, mas está em %s' % (ib, sig, uf), 'código do IBGE')
        return False
    s = 0
    for i, ch in enumerate(ib[:6]):
        p = int(ch) * (1 if i % 2 == 0 else 2)
        s += p // 10 + p % 10
    if (10 - s % 10) % 10 != int(ib[6]) and ib not in DV_EXCECOES:
        rel.erro(fonte, 'código %s com dígito verificador errado' % ib, 'código do IBGE')
        return False
    if ref is not None and ib not in ref:
        rel.erro(fonte, 'código %s não está na lista oficial de municípios do IBGE' % ib, 'fora da lista do IBGE')
        return False
    return True


def ler_ref(caminho=REF_IBGE):
    """{código: [nome, UF]} da lista oficial do IBGE, ou None se ainda não foi baixada."""
    try:
        with open(caminho, encoding='utf-8') as fh:
            d = json.load(fh)
        m = d.get('municipios') or {}
        return m if len(m) >= 5000 else None
    except (FileNotFoundError, ValueError, AttributeError):
        return None


def baixar_ibge(caminho=REF_IBGE):
    """Atualiza a lista oficial pela API de localidades do IBGE. Só grava se vier inteira e com códigos válidos."""
    import urllib.request
    with urllib.request.urlopen(IBGE_API, timeout=120) as r:
        lista = json.loads(r.read().decode('utf-8'))
    mun, rel = {}, Relatorio()
    for m in lista:
        ib = str(m.get('id', ''))
        if codigo_ibge(ib, rel, 'IBGE'):
            mun[ib] = [str(m.get('nome', '')).strip(), UF[ib[:2]]]
    if len(mun) < 5500 or rel.erros:
        raise SystemExit('lista do IBGE estranha (%d municípios, %d códigos ruins): nada foi gravado' % (len(mun), len(rel.erros)))
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, 'w', encoding='utf-8') as fh:
        json.dump({'fonte': 'IBGE, API de localidades (Divisão Territorial Brasileira): ' + IBGE_API,
                   'baixado': date.today().isoformat(), 'municipios': dict(sorted(mun.items()))},
                  fh, ensure_ascii=False, separators=(',', ':'))
    print('lista oficial do IBGE:', len(mun), 'municípios ->', caminho)
    return len(mun)


# ---------------------------------------------------------------- Anatel

def conferir_anatel(pasta, rel, ref=None, hoje=None):
    F = 'Anatel'
    if not os.path.isdir(pasta):
        rel.erro(F, 'a pasta %s não existe' % pasta)
        return None
    arquivos = sorted(f for f in os.listdir(pasta) if re.fullmatch(r'[A-Z]{2}\.json', f))
    if not arquivos:
        rel.erro(F, 'nenhum arquivo de estado (<UF>.json)')
        return None
    meses, por_uf, codigos = set(), {}, {}
    for arq in arquivos:
        uf = arq[:2]
        if uf not in SIGLAS:
            rel.erro(F, '%s: estado que não existe' % arq, 'estado inválido')
            continue
        d = ler_json(os.path.join(pasta, arq), rel, F)
        if d is None:
            continue
        if not isinstance(d, dict) or set(d) != {'fonte', 'mes', 'p', 'c'}:
            rel.erro(F, '%s: as chaves deviam ser fonte, mes, p e c' % arq, 'formato do estado')
            continue
        if not isinstance(d['fonte'], str) or len(d['fonte']) < 5:
            rel.erro(F, '%s: sem o nome da fonte' % arq, 'sem fonte')
        am = mes_valido(d['mes'], rel, F, arq, hoje)
        if am:
            meses.add(am)
        nomes = d['p']
        if not isinstance(nomes, list) or not all(isinstance(n, str) and n.strip() for n in nomes) or len(set(nomes)) != len(nomes):
            rel.erro(F, '%s: a lista de provedores (p) tem nome vazio ou repetido' % arq, 'lista de provedores')
            nomes = nomes if isinstance(nomes, list) else []
        if not isinstance(d['c'], dict) or not d['c']:
            rel.erro(F, '%s: sem cidades' % arq, 'sem cidades')
            continue
        usados = set()
        for ib, r in d['c'].items():
            onde = '%s, cidade %s' % (arq, ib)
            codigo_ibge(ib, rel, F, uf, ref)
            if not isinstance(r, list) or len(r) != 7:
                rel.erro(F, onde + ': a linha devia ter 7 colunas', 'colunas da cidade')
                continue
            nome, uf2, tot, nprov, fib, provs, recl = r
            if not isinstance(nome, str) or not nome.strip():
                rel.erro(F, onde + ': sem nome', 'nome da cidade')
            if uf2 != uf:
                rel.erro(F, onde + ': estado "%s" diferente do arquivo' % uf2, 'estado da cidade')
            if not (inteiro(tot) and tot > 0):
                rel.erro(F, onde + ': total de conexões %r inválido' % (tot,), 'total de conexões')
                tot = None
            if not (inteiro(fib) and 0 <= fib <= 100):
                rel.erro(F, onde + ': fibra %r fora de 0 a 100%%' % (fib,), 'fibra')
            if not (inteiro(recl) and recl >= -1):
                rel.erro(F, onde + ': reclamações %r inválidas' % (recl,), 'reclamações')
            if not isinstance(provs, list) or not provs:
                rel.erro(F, onde + ': sem provedores', 'sem provedores')
                continue
            if not (inteiro(nprov) and nprov >= len(provs)):
                rel.erro(F, onde + ': número de provedores %r menor que a lista' % (nprov,), 'número de provedores')
            soma = 0
            for t in provs:
                if not isinstance(t, list) or len(t) != 10:
                    rel.erro(F, onde + ': linha de provedor devia ter 10 colunas', 'colunas do provedor')
                    continue
                pi, share, pfib, vel, grow, selo, _reservado, acc, prec, topicos = t
                if not (inteiro(pi) and 0 <= pi < len(nomes)):
                    rel.erro(F, onde + ': provedor %r fora da lista' % (pi,), 'provedor fora da lista')
                else:
                    usados.add(pi)
                if not (inteiro(share) and 0 <= share <= 1000):
                    rel.erro(F, onde + ': participação %r fora de 0 a 100%%' % (share,), 'participação')
                else:
                    soma += share
                if not (inteiro(pfib) and 0 <= pfib <= 100):
                    rel.erro(F, onde + ': fibra do provedor %r fora de 0 a 100%%' % (pfib,), 'fibra do provedor')
                if not (inteiro(vel) and 0 <= vel <= VEL_ANATEL_MAX):
                    rel.erro(F, onde + ': velocidade média %r Mbps impossível' % (vel,), 'velocidade')
                if not (inteiro(grow) and -1000 <= grow <= 3001):
                    rel.erro(F, onde + ': crescimento %r fora da faixa' % (grow,), 'crescimento')
                if selo not in ('', 'A', 'B', 'C', 'D', 'E'):
                    rel.erro(F, onde + ': nota de qualidade "%s" não é de A a E' % selo, 'selo')
                if not (inteiro(acc) and acc >= 1 and (tot is None or acc <= tot)):
                    rel.erro(F, onde + ': conexões do provedor %r inválidas ou maiores que a cidade' % (acc,), 'conexões do provedor')
                if not (inteiro(prec) and prec >= -1):
                    rel.erro(F, onde + ': reclamações do provedor %r inválidas' % (prec,), 'reclamações do provedor')
                if not (isinstance(topicos, str) and re.fullmatch(r'([a-z]\d{1,3})*', topicos)):
                    rel.erro(F, onde + ': assuntos das reclamações "%s" fora do formato' % (topicos,), 'assuntos')
            if soma > 1000 + len(provs):   # cada participação é arredondada: até meio ponto de folga por provedor
                rel.erro(F, onde + ': as participações somam %.1f%%, mais que 100%%' % (soma / 10), 'participações')
            codigos[ib] = (nome, uf)
        if nomes and len(usados) < len(nomes):
            rel.aviso(F, '%s: %d nomes de provedor sem uso na lista' % (arq, len(nomes) - len(usados)))
        por_uf[uf] = len(d['c'])
    total = sum(por_uf.values())
    if len(meses) > 1:
        rel.erro(F, 'os estados estão em meses diferentes: %s' % ', '.join('%04d-%02d' % m for m in sorted(meses)), 'meses misturados')
    mes = max(meses) if meses else None
    idx = ler_json(os.path.join(pasta, 'index.json'), rel, F)
    if isinstance(idx, dict):
        if idx.get('cidades') != total or idx.get('ufs') != por_uf:
            rel.erro(F, 'index.json não bate com os arquivos dos estados (%r cidades no índice, %d nos arquivos)' % (idx.get('cidades'), total), 'índice')
        if mes and idx.get('mes') != '%04d-%02d' % mes:
            rel.erro(F, 'index.json com mês %r, os estados com %04d-%02d' % ((idx.get('mes'),) + mes), 'índice')
    cid = ler_json(os.path.join(pasta, 'cidades.json'), rel, F)
    if isinstance(cid, list):
        vistos = {}
        for c in cid:
            if not (isinstance(c, list) and len(c) == 3 and all(isinstance(x, str) for x in c)):
                rel.erro(F, 'cidades.json: linha %r fora do formato [código, nome, UF]' % (c,), 'cidades.json')
                continue
            vistos[c[0]] = (c[1], c[2])
        if vistos != codigos:
            dif = set(vistos) ^ set(codigos)
            rel.erro(F, 'cidades.json não bate com os arquivos dos estados (%d diferenças, ex.: %s)' % (len(dif), ', '.join(sorted(dif)[:3]) or 'nomes'), 'cidades.json')
    elif cid is not None:
        rel.erro(F, 'cidades.json devia ser uma lista', 'cidades.json')
    if ref is not None and codigos:
        faltam = sorted(set(ref) - set(codigos))
        if len(faltam) > 0.01 * len(ref):
            rel.erro(F, 'faltam %d dos %d municípios da lista oficial do IBGE (ex.: %s)' % (len(faltam), len(ref), ', '.join(faltam[:3])), 'municípios faltando')
        elif faltam:
            rel.aviso(F, 'faltam %d municípios da lista oficial do IBGE: %s' % (len(faltam), ', '.join(faltam[:10])))
        trocados = [ib for ib, (n, _) in codigos.items() if ib in ref and norm(n) != norm(ref[ib][0])]
        if trocados:
            rel.aviso(F, '%d nomes diferentes da lista do IBGE (o código é o que vale), ex.: %s' % (
                len(trocados), '; '.join('%s "%s" x "%s"' % (ib, codigos[ib][0], ref[ib][0]) for ib in trocados[:3])))
    if mes:
        hoje = hoje or date.today()
        atraso = meses_entre(mes, (hoje.year, hoje.month))
        if atraso > VELHO_MESES[F]:
            rel.aviso(F, 'o dado mais novo é de %04d-%02d (%d meses atrás): está ficando velho' % (mes + (atraso,)))
    conferir_anatel_resumo(pasta, rel, por_uf, mes)
    rel.ok(F, '%d cidades em %d estados, mês %s' % (total, len(por_uf), '%04d-%02d' % mes if mes else '?'))
    return {'cidades': total, 'ufs': por_uf, 'mes': mes}


def conferir_anatel_resumo(pasta, rel, por_uf, mes):
    """resumo.json (a Anatel somada por estado e no Brasil, de pipeline/anatel_resumo.py): formato, faixas, somas que
    batem (cada estado com as cidades dele, o Brasil com os estados) e em dia com os arquivos dos estados."""
    F, arq = 'Anatel', 'resumo.json'
    d = ler_json(os.path.join(pasta, arq), rel, F)
    if d is None:
        return
    if not isinstance(d, dict) or set(d) != {'fonte', 'mes', 'p', 'c'} or not isinstance(d.get('c'), dict) or not isinstance(d.get('p'), list):
        rel.erro(F, arq + ': as chaves deviam ser fonte, mes, p e c', 'formato do resumo')
        return
    if mes and d['mes'] != '%04d-%02d' % mes:
        rel.erro(F, '%s: mês %r, os estados estão em %04d-%02d' % ((arq, d['mes']) + mes), 'mês do resumo')
    if set(d['c']) != set(por_uf) | {'BR'}:
        rel.erro(F, '%s: devia ter cada estado e o Brasil (BR); diferença: %s' % (arq, ', '.join(sorted(set(d['c']) ^ (set(por_uf) | {'BR'})))), 'estados do resumo')
    nomes, soma_tot, soma_cid = d['p'], 0, 0
    for k, r in sorted(d['c'].items()):
        onde = '%s, %s' % (arq, k)
        if not isinstance(r, list) or len(r) != 9:
            rel.erro(F, onde + ': a linha devia ter 9 colunas', 'colunas do resumo')
            continue
        nome, uf2, tot, nprov, fib, provs, recl, tot_recl, n_cid = r
        if uf2 != k or not isinstance(nome, str) or not nome.strip():
            rel.erro(F, onde + ': nome ou sigla errados', 'nome do resumo')
        if not (inteiro(tot) and tot > 0 and inteiro(n_cid) and n_cid > 0):
            rel.erro(F, onde + ': total de conexões ou de cidades inválido', 'total do resumo')
            continue
        if k != 'BR':
            soma_tot += tot; soma_cid += n_cid
            if por_uf.get(k) is not None and n_cid != por_uf[k]:
                rel.erro(F, '%s: %d cidades somadas, o arquivo do estado tem %d' % (onde, n_cid, por_uf[k]), 'cidades do resumo')
        if not (inteiro(fib) and 0 <= fib <= 100) or not (inteiro(recl) and recl >= -1) or not (inteiro(tot_recl) and 0 <= tot_recl <= tot):
            rel.erro(F, onde + ': fibra, reclamações ou conexões com reclamação fora da faixa', 'faixas do resumo')
        if not isinstance(provs, list) or not provs or not (inteiro(nprov) and nprov >= len(provs)):
            rel.erro(F, onde + ': lista de provedores vazia ou maior que o número de provedores', 'provedores do resumo')
            continue
        soma = 0
        for t in provs:
            if not isinstance(t, list) or len(t) != 12:
                rel.erro(F, onde + ': linha de provedor devia ter 12 colunas', 'colunas do provedor no resumo')
                continue
            pi, share, pfib, vel, grow, selo, _res, acc, prec, top, pts, acc_rec = t
            ok = (inteiro(pi) and 0 <= pi < len(nomes) and inteiro(share) and 0 <= share <= 1000 and inteiro(pfib) and 0 <= pfib <= 100
                  and inteiro(vel) and 0 <= vel <= VEL_ANATEL_MAX and inteiro(grow) and -1000 <= grow <= 3001 and selo == '' and top == ''
                  and inteiro(acc) and 1 <= acc <= tot and inteiro(prec) and prec >= -1 and inteiro(acc_rec) and 0 <= acc_rec <= acc
                  and (pts is None or (inteiro(pts) and 20 <= pts <= 100)))
            if not ok:
                rel.erro(F, '%s: provedor %r fora das faixas' % (onde, t[:5]), 'faixas do provedor no resumo')
            elif share:
                soma += share
        if soma > 1000 + len(provs):
            rel.erro(F, '%s: as participações somam %.1f%%, mais que 100%%' % (onde, soma / 10), 'participações do resumo')
    br = d['c'].get('BR')
    if isinstance(br, list) and len(br) == 9 and (br[2] != soma_tot or br[8] != soma_cid):
        rel.erro(F, '%s: o Brasil (%r conexões, %r cidades) não é a soma dos estados (%d, %d)' % (arq, br[2], br[8], soma_tot, soma_cid), 'Brasil do resumo')
    # em dia com os arquivos dos estados: a mesma conta, feita de novo agora, tem de dar o mesmo arquivo
    try:
        import anatel_resumo
        if anatel_resumo.resumir(pasta) != d:
            rel.erro(F, arq + ' não bate com os arquivos dos estados: rode pipeline/anatel_resumo.py de novo', 'resumo desatualizado')
    except (Exception, SystemExit) as e:
        rel.erro(F, '%s: não deu para somar os estados de novo (%s)' % (arq, str(e)[:80]), 'resumo desatualizado')


# ---------------------------------------------------------------- M-Lab

def linhas_mlab(rows, n_min, nomes, rel, onde):
    """[asn, testes, download, upload ou null, ping]; devolve a soma dos testes."""
    F = 'M-Lab'
    if not isinstance(rows, list):
        rel.erro(F, onde + ': as redes deviam ser uma lista', 'formato das redes')
        return 0
    soma = 0
    for r in rows:
        if not isinstance(r, list) or len(r) != 5:
            rel.erro(F, onde + ': linha de rede devia ter 5 colunas', 'colunas da rede')
            continue
        asn, n, d, u, l = r
        if not (inteiro(asn) and 0 < asn < 2 ** 32):
            rel.erro(F, onde + ': rede (ASN) %r inválida' % (asn,), 'ASN')
        elif nomes is not None and str(asn) not in nomes:
            rel.erro(F, onde + ': rede AS%d sem nome' % asn, 'ASN sem nome')
        if not (inteiro(n) and n >= n_min):
            rel.erro(F, onde + ': %r testes, abaixo do mínimo de %d' % (n, n_min), 'amostra mínima')
        else:
            soma += n
        if not (numero(d) and 0 <= d <= VEL_MAX):
            rel.erro(F, onde + ': download %r Mbps impossível' % (d,), 'download')
        if u is not None and not (numero(u) and 0 <= u <= VEL_MAX):
            rel.erro(F, onde + ': upload %r Mbps impossível' % (u,), 'upload')
        if not (numero(l) and 0 <= l <= PING_MAX):
            rel.erro(F, onde + ': ping %r ms impossível' % (l,), 'ping')
    return soma


def cabeca_mlab(d, chaves, rel, arq, hoje):
    F = 'M-Lab'
    if not isinstance(d, dict) or not chaves <= set(d):
        rel.erro(F, '%s: faltam chaves (%s)' % (arq, ', '.join(sorted(chaves - set(d or {})))), 'formato do arquivo')
        return None
    if not isinstance(d['fonte'], str) or 'M-Lab' not in d['fonte']:
        rel.erro(F, '%s: sem o nome da fonte' % arq, 'sem fonte')
    if not isinstance(d['asn'], dict) or not all(isinstance(v, str) for v in d['asn'].values()):
        rel.erro(F, '%s: nomes das redes (asn) fora do formato' % arq, 'nomes das redes')
    return mes_valido(d['mes'], rel, F, arq, hoje)


def conferir_mlab(pasta, rel, hoje=None):
    F = 'M-Lab'
    if not os.path.isdir(pasta):
        rel.erro(F, 'a pasta %s não existe' % pasta)
        return None
    meses, out = set(), {}
    br = ler_json(os.path.join(pasta, 'br-cidades.json'), rel, F)
    if br is not None:
        am = cabeca_mlab(br, {'fonte', 'mes', 'asn', 'cidades'}, rel, 'br-cidades.json', hoje)
        if am:
            meses.add(am)
        cids = br.get('cidades') if isinstance(br, dict) else None
        if not isinstance(cids, dict) or not cids:
            rel.erro(F, 'br-cidades.json: sem cidades', 'sem cidades')
        else:
            testes = 0
            for k, rows in cids.items():
                m = re.fullmatch(r'(.+)\|([A-Z]{2})', k)
                if not m or m.group(2) not in SIGLAS:
                    rel.erro(F, 'br-cidades.json: cidade "%s" fora do formato Nome|UF' % k, 'cidade do Brasil')
                testes += linhas_mlab(rows, MIN_MLAB_CIDADE, br['asn'] if isinstance(br.get('asn'), dict) else None, rel, 'br-cidades.json, ' + k)
            out['br_cidades'], out['br_testes'] = len(cids), testes
    mundo = ler_json(os.path.join(pasta, 'mundo.json'), rel, F)
    arquivos_cid = sorted(f[:-5] for f in os.listdir(os.path.join(pasta, 'cidades')) if f.endswith('.json')) if os.path.isdir(os.path.join(pasta, 'cidades')) else []
    if mundo is not None:
        am = cabeca_mlab(mundo, {'fonte', 'mes', 'asn', 'paises', 'testes', 'com_cidades'}, rel, 'mundo.json', hoje)
        if am:
            meses.add(am)
        paises = mundo.get('paises') if isinstance(mundo, dict) else None
        if not isinstance(paises, dict) or not paises:
            rel.erro(F, 'mundo.json: sem países', 'sem países')
        else:
            tt = mundo.get('testes') if isinstance(mundo.get('testes'), dict) else {}
            for cc, rows in paises.items():
                if not re.fullmatch(r'[A-Z]{2}', cc):
                    rel.erro(F, 'mundo.json: país "%s" não é um código de 2 letras' % cc, 'código do país')
                soma = linhas_mlab(rows, MIN_MLAB_PAIS, mundo['asn'] if isinstance(mundo.get('asn'), dict) else None, rel, 'mundo.json, ' + cc)
                if not (inteiro(tt.get(cc)) and tt.get(cc) >= soma):
                    rel.erro(F, 'mundo.json: total de testes de %s (%r) menor que a soma das redes (%d)' % (cc, tt.get(cc), soma), 'total de testes')
            out['paises'] = sum(1 for v in paises.values() if v)
        if isinstance(mundo, dict) and sorted(mundo.get('com_cidades') or []) != arquivos_cid:
            rel.erro(F, 'mundo.json: com_cidades não bate com os arquivos em cidades/', 'com_cidades')
    for cc in arquivos_cid:
        arq = 'cidades/%s.json' % cc
        d = ler_json(os.path.join(pasta, 'cidades', cc + '.json'), rel, F)
        if d is None:
            continue
        am = cabeca_mlab(d, {'fonte', 'mes', 'pais', 'asn', 'cidades'}, rel, arq, hoje)
        if am:
            meses.add(am)
        if isinstance(d, dict) and d.get('pais') != cc:
            rel.erro(F, '%s: país "%s" diferente do nome do arquivo' % (arq, d.get('pais')), 'país do arquivo')
        cids = d.get('cidades') if isinstance(d, dict) else None
        if not isinstance(cids, dict) or not cids:
            rel.erro(F, arq + ': sem cidades', 'sem cidades')
            continue
        for k, rows in cids.items():
            if '|' not in k or not k.split('|')[0].strip():
                rel.erro(F, '%s: cidade "%s" fora do formato Cidade|Região' % (arq, k), 'cidade do mundo')
            linhas_mlab(rows, MIN_MLAB_CIDADE, d['asn'] if isinstance(d.get('asn'), dict) else None, rel, '%s, %s' % (arq, k))
    out['paises_cidades'] = len(arquivos_cid)
    if len(meses) > 1:
        rel.erro(F, 'os arquivos estão em meses diferentes: %s' % ', '.join('%04d-%02d' % m for m in sorted(meses)), 'meses misturados')
    out['mes'] = max(meses) if meses else None
    if out['mes']:
        hoje = hoje or date.today()
        atraso = meses_entre(out['mes'], (hoje.year, hoje.month))
        if atraso > VELHO_MESES[F]:
            rel.aviso(F, 'o dado mais novo é de %04d-%02d (%d meses atrás): está ficando velho' % (out['mes'] + (atraso,)))
    rel.ok(F, '%s cidades no Brasil, %s países com redes, %d países com cidades, mês %s' % (
        out.get('br_cidades', '?'), out.get('paises', '?'), len(arquivos_cid), '%04d-%02d' % out['mes'] if out['mes'] else '?'))
    return out


# ---------------------------------------------------------------- bairros do IBGE (CNEFE)

def decodifica(s):
    """O contrário do enc() do bairros_ibge.py: números inteiros em zigue-zague, 5 bits por letra."""
    out, v, sh = [], 0, 0
    for ch in s:
        c = AL_IX.get(ch)
        if c is None:
            return None
        v |= (c & 31) << sh
        if c & 32:
            sh += 5
            continue
        out.append(-(v + 1) // 2 if v & 1 else v // 2)
        v, sh = 0, 0
    return out if sh == 0 else None


def conferir_bairros(pasta, rel, ref=None):
    F = 'Bairros (IBGE)'
    if not os.path.isdir(pasta):
        rel.erro(F, 'a pasta %s não existe' % pasta)
        return None
    arquivos = sorted(f[:-5] for f in os.listdir(pasta) if re.fullmatch(r'\d{7}\.json', f))
    idx = ler_json(os.path.join(pasta, 'index.json'), rel, F)
    if isinstance(idx, dict) and sorted(idx) != arquivos:
        dif = set(idx) ^ set(arquivos)
        rel.erro(F, 'index.json não bate com os arquivos (%d diferenças, ex.: %s)' % (len(dif), ', '.join(sorted(dif)[:3])), 'índice')
    oeste, sul, leste, norte = BRASIL
    for ib in arquivos:
        arq = ib + '.json'
        if not codigo_ibge(ib, rel, F, None, ref):
            continue
        d = ler_json(os.path.join(pasta, arq), rel, F)
        if d is None:
            continue
        if not isinstance(d, dict) or not {'fonte', 'cidade', 'o', 'b'} <= set(d):
            rel.erro(F, arq + ': as chaves deviam ser fonte, cidade, o e b', 'formato do bairro')
            continue
        m = re.fullmatch(r'(.+)\|([A-Z]{2})', str(d['cidade']))
        if not m or m.group(2) != UF[ib[:2]]:
            rel.erro(F, '%s: cidade "%s" sem o estado certo (%s)' % (arq, d['cidade'], UF[ib[:2]]), 'estado do bairro')
        o = d['o']
        if not (isinstance(o, list) and len(o) == 2 and all(numero(x) for x in o) and oeste <= o[0] <= leste and sul <= o[1] <= norte):
            rel.erro(F, '%s: centro %r fora do Brasil' % (arq, o), 'centro fora do Brasil')
            continue
        if not isinstance(d['b'], dict):
            rel.erro(F, arq + ': bairros (b) fora do formato', 'formato do bairro')
            continue
        for nome, aneis in d['b'].items():
            if not str(nome).strip() or not isinstance(aneis, list) or not aneis:
                rel.erro(F, '%s: bairro "%s" sem desenho' % (arq, nome), 'bairro sem desenho')
                continue
            for s in aneis:
                nums = decodifica(s) if isinstance(s, str) else None
                if not nums or len(nums) % 2 or len(nums) < 6:
                    rel.erro(F, '%s: o desenho do bairro "%s" não decodifica' % (arq, nome), 'desenho quebrado')
                    break
                x, y, fora = round(o[0] * 1e5), round(o[1] * 1e5), False
                for i in range(0, len(nums), 2):
                    x += nums[i]; y += nums[i + 1]
                    if not (oeste <= x / 1e5 <= leste and sul <= y / 1e5 <= norte):
                        fora = True
                        break
                if fora:
                    rel.erro(F, '%s: o bairro "%s" sai do Brasil' % (arq, nome), 'bairro fora do Brasil')
                    break
    if ref is not None:
        faltam = sorted(set(ref) - set(arquivos))
        if faltam:   # municípios criados depois do Censo de 2022 não têm endereços no CNEFE
            rel.aviso(F, '%d municípios da lista do IBGE sem bairros: %s' % (len(faltam), ', '.join(faltam[:10])))
    rel.ok(F, '%d municípios com bairros' % len(arquivos))
    return {'municipios': len(arquivos)}


# ---------------------------------------------------------------- provedores e registro de países

def conferir_provedores(pasta, rel):
    F = 'Provedores'
    d = ler_json(os.path.join(pasta, 'asn.json'), rel, F)
    if d is None:
        return None
    marcas = d.get('marcas') if isinstance(d, dict) else None
    if not isinstance(marcas, dict) or not marcas:
        rel.erro(F, 'asn.json sem marcas', 'formato')
        return None
    for asn, nome in marcas.items():
        if not re.fullmatch(r'[1-9]\d{0,9}', str(asn)) or not isinstance(nome, str) or not nome.strip() or len(nome) > 60:
            rel.erro(F, 'asn.json: "%s": "%s" fora do formato (número da rede: nome curto)' % (asn, nome), 'marca')
    rel.ok(F, '%d marcas de rede' % len(marcas))
    return {'marcas': len(marcas)}


def conferir_paises(pasta, rel):
    F = 'Registro de países'
    d = ler_json(os.path.join(pasta, 'capacidades.json'), rel, F)
    if d is None:
        return None
    if not isinstance(d, dict) or not {'fontes', 'padrao', 'paises', 'regras'} <= set(d):
        rel.erro(F, 'capacidades.json sem fontes, padrao, paises ou regras', 'formato')
        return None
    ficha = {'nome', 'tipo', 'niveis', 'arquivo', 'data', 'frequencia', 'licenca', 'comercial', 'cobertura', 'amostra_minima'}
    for k, f in d['fontes'].items():
        falta = ficha - set(f)
        if falta:
            rel.erro(F, 'a fonte %s está sem ficha completa (falta %s)' % (k, ', '.join(sorted(falta))), 'ficha')
        elif f['comercial'] is not True:
            rel.erro(F, 'a fonte %s não permite uso comercial: não pode estar ativa' % k, 'licença')
    ordem = ['rua', 'bairro', 'cidade', 'pais']
    for cc, p in [('mundo', {'niveis': d['padrao']})] + list(d['paises'].items()):
        for nv, fs in (p.get('niveis') or {}).items():
            for f in fs:
                if f not in d['fontes']:
                    rel.erro(F, '%s, %s: fonte %s sem ficha' % (cc, nv, f), 'fonte sem ficha')
                elif nv in ordem and nv not in d['fontes'][f]['niveis']:
                    rel.erro(F, '%s: a fonte %s não chega ao nível %s' % (cc, f, nv), 'nível')
    rel.ok(F, '%d fontes ativas, %d países' % (len(d['fontes']), len(d['paises'])))
    out = {'paises': len(d['paises'])}
    cont = os.path.join(pasta, 'contornos')
    if os.path.isdir(cont):
        out['contornos'] = conferir_contornos(cont, rel)
    return out


def conferir_contornos(pasta, rel):
    """o contorno de reserva de cada país (pipeline/contornos_paises.py, Natural Earth): um arquivo por código ISO de
    duas letras, cada um com polígonos fechados, coordenadas possíveis, o código certo e o nome"""
    F = 'Contorno dos países'
    arqs = sorted(a for a in os.listdir(pasta) if a.endswith('.json'))
    ok = 0
    for arq in arqs:
        cc = arq[:-5]
        if not re.fullmatch(r'[A-Z]{2}', cc):
            rel.erro(F, '%s: o nome tem de ser o código do país (duas letras maiúsculas)' % arq, 'formato'); continue
        d = ler_json(os.path.join(pasta, arq), rel, F)
        if d is None:
            continue
        fs = d.get('features') if isinstance(d, dict) and d.get('type') == 'FeatureCollection' else None
        if not fs:
            rel.erro(F, '%s: não é um FeatureCollection com contornos' % arq, 'formato'); continue
        erro = ''
        for f in fs:
            pr, g = f.get('properties') or {}, f.get('geometry') or {}
            if pr.get('cc') != cc or not pr.get('name'):
                erro = 'código (%s) ou nome faltando' % pr.get('cc'); break
            ps = [g.get('coordinates')] if g.get('type') == 'Polygon' else g.get('coordinates') if g.get('type') == 'MultiPolygon' else None
            if not ps:
                erro = 'geometria %s (tem de ser Polygon ou MultiPolygon)' % g.get('type'); break
            for poli in ps:
                for anel in poli or [[]]:
                    if len(anel) < 4 or anel[0] != anel[-1]:
                        erro = 'anel aberto ou com menos de 4 pontos'; break
                    if any(not (-180 <= c[0] <= 180 and -90 <= c[1] <= 90) for c in anel):
                        erro = 'coordenada fora do mapa'; break
                if erro:
                    break
            if erro:
                break
        if erro:
            rel.erro(F, '%s: %s' % (arq, erro), 'formato')
        else:
            ok += 1
    if ok < 200:
        rel.erro(F, 'só %d países com contorno (o Natural Earth tem mais de 230): parece pasta quebrada' % ok, 'contagem')
    else:
        rel.ok(F, '%d países' % ok)
    return ok


# ---------------------------------------------------------------- comparação com a versão publicada

def caiu(rel, fonte, nome, antes, depois, chave):
    if not antes or depois is None:
        return
    lim = QUEDA_MAX[chave]
    if depois < antes * (1 - lim):
        rel.erro(fonte, '%s caiu de %d para %d (mais de %d%% a menos): parece arquivo quebrado, nada foi publicado' % (
            nome, antes, depois, round(lim * 100)), 'queda')
    elif depois < antes:
        rel.aviso(fonte, '%s: %d antes, %d agora' % (nome, antes, depois))


def comparar(rel, antes, depois):
    """antes e depois: {fonte: resumo} devolvidos pelas conferências."""
    a, d = antes.get('anatel'), depois.get('anatel')
    if a and d:
        caiu(rel, 'Anatel', 'O número de cidades', a['cidades'], d['cidades'], 'anatel_cidades')
        for uf, n in a['ufs'].items():
            if n >= 10:
                caiu(rel, 'Anatel', 'O número de cidades de ' + uf, n, d['ufs'].get(uf, 0), 'anatel_uf')
        if a['mes'] and d['mes']:
            if d['mes'] < a['mes']:
                rel.erro('Anatel', 'o mês voltou para trás (%04d-%02d depois de %04d-%02d)' % (d['mes'] + a['mes']), 'mês para trás')
            elif d['mes'] == a['mes']:
                rel.aviso('Anatel', 'mesmo mês da versão publicada (%04d-%02d): a Anatel ainda não publicou o mês novo' % d['mes'])
    a, d = antes.get('mlab'), depois.get('mlab')
    if a and d:
        caiu(rel, 'M-Lab', 'O número de cidades do Brasil', a.get('br_cidades'), d.get('br_cidades'), 'mlab_br_cidades')
        caiu(rel, 'M-Lab', 'O total de testes no Brasil', a.get('br_testes'), d.get('br_testes'), 'mlab_br_testes')
        caiu(rel, 'M-Lab', 'O número de países com redes', a.get('paises'), d.get('paises'), 'mlab_paises')
        caiu(rel, 'M-Lab', 'O número de países com cidades', a.get('paises_cidades'), d.get('paises_cidades'), 'mlab_paises_cidades')
        if a.get('mes') and d.get('mes'):
            if d['mes'] < a['mes']:
                rel.erro('M-Lab', 'o mês voltou para trás (%04d-%02d depois de %04d-%02d)' % (d['mes'] + a['mes']), 'mês para trás')
            elif d['mes'] == a['mes']:
                rel.aviso('M-Lab', 'mesmo mês da versão publicada (%04d-%02d)' % d['mes'])
    a, d = antes.get('bairros'), depois.get('bairros')
    if a and d:
        caiu(rel, 'Bairros (IBGE)', 'O número de municípios com bairros', a['municipios'], d['municipios'], 'bairros')
    a, d = antes.get('paises'), depois.get('paises')
    if a and d:
        caiu(rel, 'Contorno dos países', 'O número de países com contorno', a.get('contornos'), d.get('contornos'), 'paises_contornos')


def conferir_tudo(pasta, rel, so=FONTES, ref=None, hoje=None):
    out = {}
    if 'anatel' in so:
        out['anatel'] = conferir_anatel(os.path.join(pasta, 'anatel'), rel, ref, hoje)
    if 'mlab' in so:
        out['mlab'] = conferir_mlab(os.path.join(pasta, 'mlab'), rel, hoje)
    if 'bairros' in so:
        out['bairros'] = conferir_bairros(os.path.join(pasta, 'bairros'), rel, ref)
    if 'provedores' in so:
        out['provedores'] = conferir_provedores(os.path.join(pasta, 'provedores'), rel)
    if 'paises' in so:
        out['paises'] = conferir_paises(os.path.join(pasta, 'paises'), rel)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description='Confere os dados antes de publicar.')
    ap.add_argument('pasta', nargs='?', default=DADOS)
    ap.add_argument('--antes', help='cópia da pasta dados/ de antes de rodar os pipelines (para comparar as contagens)')
    ap.add_argument('--so', default=','.join(FONTES), help='fontes separadas por vírgula')
    ap.add_argument('--ref', default=REF_IBGE, help='lista oficial de municípios do IBGE')
    ap.add_argument('--baixar-ibge', action='store_true', help='só atualiza a lista oficial de municípios e sai')
    a = ap.parse_args(argv)
    if a.baixar_ibge:
        baixar_ibge(a.ref)
        return 0
    so = [s.strip() for s in a.so.split(',') if s.strip()]
    ruins = [s for s in so if s not in FONTES]
    if ruins:
        ap.error('fonte desconhecida: ' + ', '.join(ruins))
    rel, ref = Relatorio(), ler_ref(a.ref)
    if ref is None:
        rel.aviso('IBGE', 'sem a lista oficial de municípios (%s): conferi só o formato e o dígito verificador dos códigos' % os.path.basename(a.ref))
    depois = conferir_tudo(a.pasta, rel, so, ref)
    if a.antes:
        antes = conferir_tudo(a.antes, Relatorio(), so, None)   # a versão publicada só serve para contar
        comparar(rel, antes, depois)
    txt = rel.texto()
    print(txt)
    resumo = os.environ.get('GITHUB_STEP_SUMMARY')
    if resumo:
        with open(resumo, 'a', encoding='utf-8') as fh:
            fh.write('# Conferência dos dados\n\n' + txt)
    if rel.erros:
        print('%d erro(s): nada deve ser publicado.' % len(rel.erros), file=sys.stderr)
        return 1
    print('Tudo conferido: pode publicar.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
