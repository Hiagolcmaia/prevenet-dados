"""Testes da conferência antes de publicar (pipeline/conferir.py), com dados de exemplo e sem internet.
Rode: python tests/test_conferir.py"""
import copy, json, os, shutil, sys, tempfile
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import conferir as C
import anatel_resumo as R

HOJE = date(2026, 12, 4)
AL = C.AL


def enc(nums):   # o mesmo formato do bairros_ibge.py (sem precisar de numpy e shapely aqui)
    s = []
    for v in nums:
        v = -v * 2 - 1 if v < 0 else v * 2
        while v >= 32:
            s.append(AL[(v & 31) | 32]); v //= 32
        s.append(AL[v])
    return ''.join(s)


def anel(o, pts):
    px, py, nums = round(o[0] * 1e5), round(o[1] * 1e5), []
    for lon, lat in pts:
        X, Y = round(lon * 1e5), round(lat * 1e5)
        nums += [X - px, Y - py]; px, py = X, Y
    return enc(nums)


JF, VR = '3136702', '3306305'   # Juiz de Fora (MG) e Volta Redonda (RJ), códigos públicos do IBGE
O_JF = [-43.35, -21.76]
BASE = {
    'anatel/MG.json': {'fonte': 'Anatel, dados abertos', 'mes': '2026-09', 'p': ['VERO', 'Zamix'],
                       'c': {JF: ['Juiz de Fora', 'MG', 1000, 2, 60, [[0, 600, 80, 400, 50, 'A', 0, 600, 12, 'q40c30'], [1, 400, 30, 300, 1000, '', 0, 400, -1, '']], 777]}},
    'anatel/RJ.json': {'fonte': 'Anatel, dados abertos', 'mes': '2026-09', 'p': ['Zamix'],
                       'c': {VR: ['Volta Redonda', 'RJ', 500, 1, 100, [[0, 1000, 100, 600, 100, '', 0, 500, 3, 'c100']], 10]}},
    'anatel/index.json': {'mes': '2026-09', 'ufs': {'MG': 1, 'RJ': 1}, 'cidades': 2},
    'anatel/cidades.json': [[JF, 'Juiz de Fora', 'MG'], [VR, 'Volta Redonda', 'RJ']],
    'mlab/br-cidades.json': {'fonte': 'M-Lab Monthly Stats (NDT), 2026-10', 'mes': '2026-10', 'asn': {'28171': 'Zamix', '26599': 'Vivo'},
                             'cidades': {'Juiz de Fora|MG': [[28171, 64, 300, 150, 12], [26599, 791, 200, None, 15]]}},
    'mlab/mundo.json': {'fonte': 'M-Lab Monthly Stats (NDT), 2026-10', 'mes': '2026-10', 'asn': {'10318': 'Telecom Argentina'},
                        'paises': {'AR': [[10318, 500, 80, 30, 20]], 'AQ': []}, 'testes': {'AR': 900, 'AQ': 3}, 'com_cidades': ['AR']},
    'mlab/cidades/AR.json': {'fonte': 'M-Lab Monthly Stats (NDT), 2026-10', 'mes': '2026-10', 'pais': 'AR', 'asn': {'10318': 'Telecom Argentina'},
                             'cidades': {'La Plata|Buenos Aires': [[10318, 500, 80, 30, 20]]}},
    'bairros/index.json': {JF: 'Juiz de Fora|MG'},
    'bairros/%s.json' % JF: {'fonte': 'IBGE CNEFE 2022', 'cidade': 'Juiz de Fora|MG', 'o': O_JF,
                             'b': {'CENTRO': [anel(O_JF, [(-43.351, -21.761), (-43.345, -21.762), (-43.346, -21.756)])]}},
    'provedores/asn.json': {'sobre': 'x', 'marcas': {'28171': 'Zamix', '26599': 'Vivo'}},
    'paises/capacidades.json': {'regras': {}, 'padrao': {'cidade': ['mlab']}, 'paises': {'BR': {'niveis': {'cidade': ['mlab']}}},
                                'fontes': {'mlab': {'nome': 'M-Lab', 'tipo': 'medido', 'niveis': ['cidade', 'pais'], 'arquivo': 'mlab/', 'data': 'mês anterior',
                                                    'frequencia': 'mensal', 'licenca': 'CC0', 'comercial': True, 'cobertura': 'mundo', 'amostra_minima': {'testes': 30}}}},
}
REF = {JF: ['Juiz de Fora', 'MG'], VR: ['Volta Redonda', 'RJ']}


def montar(dados, raiz=None):
    raiz = raiz or tempfile.mkdtemp()
    for caminho, conteudo in dados.items():
        f = os.path.join(raiz, caminho)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, 'w', encoding='utf-8') as fh:
            json.dump(conteudo, fh, ensure_ascii=False)
    # a Anatel somada por estado e no Brasil sai dos arquivos dos estados, como no workflow (o teste que quiser outro
    # resumo põe 'anatel/resumo.json' nos dados); com um estado quebrado de propósito, fica sem (e a conferência acusa)
    pasta = os.path.join(raiz, 'anatel')
    if 'anatel/resumo.json' not in dados and os.path.isdir(pasta):
        try:
            with open(os.path.join(pasta, 'resumo.json'), 'w', encoding='utf-8') as fh:
                fh.write(R.texto(R.resumir(pasta)))
        except (Exception, SystemExit):
            pass
    return raiz


def rodar(dados, ref=REF, so=C.FONTES):
    pasta = montar(dados)
    rel = C.Relatorio()
    out = C.conferir_tudo(pasta, rel, so, ref, HOJE)
    shutil.rmtree(pasta)
    return rel, out


def com(mudar):
    d = copy.deepcopy(BASE)
    mudar(d)
    return d


def tem_erro(rel, pedaco):
    return any(pedaco in m for _, m in rel.erros)


def tem_aviso(rel, pedaco):
    return any(pedaco in m for _, m in rel.avisos)


CASOS = []


def caso(f):
    CASOS.append(f)
    return f


@caso
def teste_dados_certos_passam():
    rel, out = rodar(BASE)
    assert not rel.erros, rel.erros
    assert out['anatel']['cidades'] == 2 and out['mlab']['br_cidades'] == 1 and out['bairros']['municipios'] == 1, out


@caso
def teste_decodifica_o_desenho_do_bairro():
    s = anel(O_JF, [(-43.351, -21.761), (-43.345, -21.762)])
    assert C.decodifica(s) == [-100, -100, 600, -100], C.decodifica(s)
    assert C.decodifica('*') is None and C.decodifica(AL[40]) is None   # letra estranha e número cortado no meio


@caso
def teste_faixas_da_anatel():
    def ruim(d):
        jf = d['anatel/MG.json']['c'][JF]
        jf[5][0][1] = 1200        # participação acima de 100%
        jf[5][0][2] = 150         # fibra acima de 100%
        jf[5][1][3] = -5          # velocidade negativa
        jf[5][1][5] = 'Z'         # nota de qualidade que não existe
        jf[4] = -1                # fibra da cidade negativa
    rel, _ = rodar(com(ruim))
    for p in ('participação 1200', 'fibra do provedor 150', 'velocidade média -5', 'nota de qualidade "Z"', 'fibra -1'):
        assert tem_erro(rel, p), (p, rel.erros)


@caso
def teste_formato_da_anatel():
    def ruim(d):
        d['anatel/MG.json']['c'][JF][5][0] = d['anatel/MG.json']['c'][JF][5][0][:9]   # coluna faltando
        d['anatel/RJ.json']['c'][VR] = d['anatel/RJ.json']['c'][VR][:6]                # cidade sem a última coluna
    rel, _ = rodar(com(ruim))
    assert tem_erro(rel, '10 colunas') and tem_erro(rel, '7 colunas'), rel.erros


@caso
def teste_codigos_do_ibge():
    def dv_errado(d):
        mg = d['anatel/MG.json']['c']; mg['3136703'] = mg.pop(JF)
        d['anatel/index.json'] = {'mes': '2026-09', 'ufs': {'MG': 1, 'RJ': 1}, 'cidades': 2}
        d['anatel/cidades.json'] = [['3136703', 'Juiz de Fora', 'MG'], [VR, 'Volta Redonda', 'RJ']]
    rel, _ = rodar(com(dv_errado), ref=None)
    assert tem_erro(rel, 'dígito verificador'), rel.erros
    def estado_errado(d):
        d['anatel/RJ.json']['c'][JF] = d['anatel/MG.json']['c'][JF]
    rel, _ = rodar(com(estado_errado), ref=None)
    assert tem_erro(rel, 'é de MG, mas está em RJ'), rel.erros
    # código com dígito certo, mas fora da lista oficial (ex.: município que não existe mais)
    rel, _ = rodar(BASE, ref={JF: ['Juiz de Fora', 'MG']})
    assert tem_erro(rel, 'não está na lista oficial'), rel.erros
    # as exceções do IBGE ao dígito verificador valem
    r = C.Relatorio()
    assert C.codigo_ibge('2201919', r, 'x', 'PI') and C.codigo_ibge('5203962', r, 'x', 'GO') and not r.erros, r.erros


@caso
def teste_lista_oficial_e_municipios_faltando():
    ref = dict(REF)
    for i in range(3):   # três municípios da lista oficial que não vieram (mais de 1% de 5)
        ref['31%05d' % i] = ['Cidade %d' % i, 'MG']
    rel, _ = rodar(BASE, ref=ref, so=('anatel',))
    assert tem_erro(rel, 'faltam 3 dos 5 municípios'), rel.erros
    ref2 = dict(REF); ref2[JF] = ['Juiz de Fora (nome novo)', 'MG']
    rel, _ = rodar(BASE, ref=ref2, so=('anatel',))
    assert not rel.erros and tem_aviso(rel, 'nomes diferentes da lista do IBGE'), (rel.erros, rel.avisos)


@caso
def teste_indices_que_nao_batem():
    def ruim(d):
        d['anatel/index.json']['cidades'] = 3
        d['anatel/cidades.json'] = d['anatel/cidades.json'][:1]
        d['bairros/index.json']['3550308'] = 'São Paulo|SP'
    rel, _ = rodar(com(ruim))
    assert tem_erro(rel, 'index.json não bate com os arquivos dos estados') and tem_erro(rel, 'cidades.json não bate'), rel.erros
    assert tem_erro(rel, 'index.json não bate com os arquivos (1 diferenças'), rel.erros


@caso
def teste_meses():
    def misturado(d):
        d['anatel/RJ.json']['mes'] = '2026-08'
    rel, _ = rodar(com(misturado), so=('anatel',))
    assert tem_erro(rel, 'meses diferentes'), rel.erros
    def futuro(d):
        for k in ('mlab/br-cidades.json', 'mlab/mundo.json', 'mlab/cidades/AR.json'):
            d[k]['mes'] = '2027-01'
    rel, _ = rodar(com(futuro), so=('mlab',))
    assert tem_erro(rel, 'impossível (antes de 2019 ou no futuro)'), rel.erros
    def torto(d):
        d['anatel/MG.json']['mes'] = '2026-13'
    rel, _ = rodar(com(torto), so=('anatel',))
    assert tem_erro(rel, 'fora do formato AAAA-MM'), rel.erros


@caso
def teste_dado_velho_ganha_aviso():
    def velho(d):
        for k in ('anatel/MG.json', 'anatel/RJ.json'):
            d[k]['mes'] = '2026-01'
        d['anatel/index.json']['mes'] = '2026-01'
        for k in ('mlab/br-cidades.json', 'mlab/mundo.json', 'mlab/cidades/AR.json'):
            d[k]['mes'] = '2026-07'
    rel, _ = rodar(com(velho), so=('anatel', 'mlab'))
    assert not rel.erros, rel.erros
    assert tem_aviso(rel, 'de 2026-01 (11 meses atrás)') and tem_aviso(rel, 'de 2026-07 (5 meses atrás)'), rel.avisos


@caso
def teste_faixas_do_mlab():
    def ruim(d):
        jf = d['mlab/br-cidades.json']['cidades']['Juiz de Fora|MG']
        jf[0][1] = 12              # menos de 30 testes
        jf[1][2] = -3              # download negativo
        jf[1][4] = 99999           # ping impossível
        d['mlab/mundo.json']['paises']['AR'][0][1] = 50   # país com rede abaixo de 100 testes
        d['mlab/cidades/AR.json']['cidades']['La Plata|Buenos Aires'][0][3] = 50000   # upload de 50 Gbps
        d['mlab/cidades/AR.json']['asn'] = {}             # rede sem nome
    rel, _ = rodar(com(ruim), so=('mlab',))
    for p in ('12 testes, abaixo do mínimo de 30', 'download -3', 'ping 99999', '50 testes, abaixo do mínimo de 100', 'upload 50000', 'AS10318 sem nome'):
        assert tem_erro(rel, p), (p, rel.erros)


@caso
def teste_mlab_arquivos_que_nao_batem():
    def ruim(d):
        d['mlab/mundo.json']['com_cidades'] = ['AR', 'US']
        d['mlab/cidades/AR.json']['pais'] = 'UY'
        d['mlab/mundo.json']['testes']['AR'] = 10
    rel, _ = rodar(com(ruim), so=('mlab',))
    for p in ('com_cidades não bate', 'país "UY" diferente', 'total de testes de AR'):
        assert tem_erro(rel, p), (p, rel.erros)


@caso
def teste_bairros():
    def ruim(d):
        b = d['bairros/%s.json' % JF]['b']
        b['LONGE'] = [anel(O_JF, [(-43.3, -21.7), (-10.0, -21.7), (-43.3, -21.8)])]   # sai do Brasil (no mar, perto da África)
        b['QUEBRADO'] = [AL[40]]                                                     # número cortado no meio
        b['VAZIO'] = []
    rel, _ = rodar(com(ruim), so=('bairros',))
    for p in ('"LONGE" sai do Brasil', '"QUEBRADO" não decodifica', '"VAZIO" sem desenho'):
        assert tem_erro(rel, p), (p, rel.erros)
    def centro(d):
        d['bairros/%s.json' % JF]['o'] = [2.35, 48.85]   # Paris
    rel, _ = rodar(com(centro), so=('bairros',))
    assert tem_erro(rel, 'fora do Brasil'), rel.erros


@caso
def teste_registro_de_paises():
    def ruim(d):
        f = d['paises/capacidades.json']['fontes']['mlab']
        del f['licenca']
        d['paises/capacidades.json']['paises']['BR']['niveis']['rua'] = ['mlab', 'anatel']
    rel, _ = rodar(com(ruim), so=('paises',))
    for p in ('sem ficha completa (falta licenca)', 'não chega ao nível rua', 'fonte anatel sem ficha'):
        assert tem_erro(rel, p), (p, rel.erros)


@caso
def teste_contorno_dos_paises():
    """o contorno de reserva de cada país (Natural Earth): nome certo, polígono fechado, coordenadas possíveis, e pelo
    menos 200 países (menos que isso é pasta quebrada)"""
    quad = lambda x, y: [[[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]]]
    def muitos(d):
        for i in range(205):
            cc = chr(65 + i // 26) + chr(65 + i % 26)
            d['paises/contornos/%s.json' % cc] = {'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'properties': {'cc': cc, 'name': 'País ' + cc},
                                                    'geometry': {'type': 'Polygon', 'coordinates': quad(i % 170, 0)}}]}
    rel, out = rodar(com(muitos), so=('paises',))
    assert not rel.erros, rel.erros
    assert out['paises']['contornos'] == 205, out
    def ruins(d):
        muitos(d)
        d['paises/contornos/AA.json']['features'][0]['geometry']['coordinates'][0].pop()               # anel aberto
        d['paises/contornos/AB.json']['features'][0]['geometry']['coordinates'] = quad(200, 0)          # fora do mapa
        d['paises/contornos/AC.json']['features'][0]['properties']['cc'] = 'ZZ'                         # código trocado
        d['paises/contornos/br.json'] = d['paises/contornos/AD.json']                                   # nome errado
    rel, _ = rodar(com(ruins), so=('paises',))
    for p in ('AA.json: anel aberto', 'AB.json: coordenada fora do mapa', 'AC.json: código (ZZ)', 'br.json: o nome tem de ser'):
        assert tem_erro(rel, p), (p, rel.erros)
    def poucos(d):
        d['paises/contornos/BR.json'] = {'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'properties': {'cc': 'BR', 'name': 'Brasil'},
                                          'geometry': {'type': 'Polygon', 'coordinates': quad(-50, -20)}}]}
    rel, _ = rodar(com(poucos), so=('paises',))
    assert tem_erro(rel, 'parece pasta quebrada'), rel.erros
    # a contagem comparada com a versão publicada
    rel = C.Relatorio()
    C.comparar(rel, {'paises': {'paises': 113, 'contornos': 237}}, {'paises': {'paises': 113, 'contornos': 210}})
    assert tem_erro(rel, 'O número de países com contorno caiu'), rel.erros


@caso
def teste_queda_na_contagem_para_tudo():
    antes = {'anatel': {'cidades': 5571, 'ufs': {'MG': 853, 'RJ': 92}, 'mes': (2026, 8)},
             'mlab': {'br_cidades': 1417, 'br_testes': 100000, 'paises': 203, 'paises_cidades': 185, 'mes': (2026, 9)},
             'bairros': {'municipios': 5570}}
    depois = {'anatel': {'cidades': 5400, 'ufs': {'MG': 700, 'RJ': 92}, 'mes': (2026, 9)},
              'mlab': {'br_cidades': 1300, 'br_testes': 40000, 'paises': 200, 'paises_cidades': 180, 'mes': (2026, 8)},
              'bairros': {'municipios': 5000}}
    rel = C.Relatorio()
    C.comparar(rel, antes, depois)
    for p in ('O número de cidades caiu de 5571 para 5400', 'cidades de MG caiu de 853 para 700', 'total de testes no Brasil caiu',
              'municípios com bairros caiu', 'o mês voltou para trás'):
        assert tem_erro(rel, p), (p, rel.erros)
    assert not tem_erro(rel, 'cidades do Brasil caiu') and tem_aviso(rel, 'O número de cidades do Brasil: 1417 antes, 1300 agora'), (rel.erros, rel.avisos)
    rel = C.Relatorio()
    C.comparar(rel, antes, antes)
    assert not rel.erros and tem_aviso(rel, 'a Anatel ainda não publicou o mês novo'), (rel.erros, rel.avisos)


@caso
def teste_linha_de_comando():
    pasta, antes = montar(BASE), montar(BASE)
    ref = os.path.join(tempfile.mkdtemp(), 'ref.json')
    json.dump({'municipios': {('31%05d' % i): ['x', 'MG'] for i in range(5000)}}, open(ref, 'w'))
    assert C.ler_ref(ref) is not None and C.ler_ref(ref + '.nao') is None
    resumo = os.path.join(tempfile.mkdtemp(), 'resumo.md')
    os.environ['GITHUB_STEP_SUMMARY'] = resumo
    try:
        # sem a lista oficial (o arquivo não existe): passa, com aviso
        assert C.main([pasta, '--antes', antes, '--ref', ref + '.nao']) == 0
        assert 'Conferência dos dados' in open(resumo, encoding='utf-8').read()
        # um estado inteiro some: para
        os.remove(os.path.join(pasta, 'anatel', 'RJ.json'))
        assert C.main([pasta, '--antes', antes, '--so', 'anatel', '--ref', ref + '.nao']) == 1
        assert C.main([antes, '--so', 'mlab,bairros', '--ref', ref + '.nao']) == 0
    finally:
        del os.environ['GITHUB_STEP_SUMMARY']
        shutil.rmtree(pasta); shutil.rmtree(antes)


@caso
def teste_resumo_da_anatel():
    """a Anatel somada por estado e no Brasil (resumo.json) tem de estar em dia com os arquivos dos estados"""
    pasta = montar(BASE)
    certo = json.load(open(os.path.join(pasta, 'anatel', 'resumo.json'), encoding='utf-8'))
    shutil.rmtree(pasta)
    assert certo['c']['BR'][2] == 1500 and certo['c']['BR'][8] == 2, certo['c']['BR']
    # arquivo de um estado mudou depois do resumo: para (o resumo ficou velho)
    velho = com(lambda d: d.update({'anatel/resumo.json': copy.deepcopy(certo)}))
    velho['anatel/MG.json']['c'][JF][2] = 1100
    rel, _ = rodar(velho, so=('anatel',))
    assert tem_erro(rel, 'resumo.json não bate com os arquivos dos estados'), rel.erros
    # o Brasil que não é a soma dos estados
    def br_errado(d):
        r = copy.deepcopy(certo); r['c']['BR'][2] = 9999; d['anatel/resumo.json'] = r
    rel, _ = rodar(com(br_errado), so=('anatel',))
    assert tem_erro(rel, 'não é a soma dos estados'), rel.erros
    # sem o resumo: para
    def sem(d):
        d['anatel/resumo.json'] = None
    pasta = montar(com(sem)); os.remove(os.path.join(pasta, 'anatel', 'resumo.json'))
    rel = C.Relatorio(); C.conferir_tudo(pasta, rel, ('anatel',), REF, HOJE); shutil.rmtree(pasta)
    assert tem_erro(rel, 'falta o arquivo resumo.json'), rel.erros
    # provedor fora da faixa no resumo (participação acima de 100%)
    def faixa(d):
        r = copy.deepcopy(certo); r['c']['MG'][5][0][1] = 1200; d['anatel/resumo.json'] = r
    rel, _ = rodar(com(faixa), so=('anatel',))
    assert tem_erro(rel, 'fora das faixas'), rel.erros


def main():
    falhas = 0
    for f in CASOS:
        try:
            f(); print('ok   ', f.__name__)
        except AssertionError as e:
            falhas += 1; print('FALHA', f.__name__, str(e)[:600])
    print('\n%d testes, %d falhas' % (len(CASOS), falhas))
    sys.exit(1 if falhas else 0)


if __name__ == '__main__':
    main()
