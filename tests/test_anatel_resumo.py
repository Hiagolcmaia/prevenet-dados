"""Teste da Anatel somada por estado e no Brasil (pipeline/anatel_resumo.py), com dados de exemplo e sem internet.
Rode: python tests/test_anatel_resumo.py"""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import anatel_resumo as R

JF, CA, VR = '3136702', '3110608', '3306305'   # Juiz de Fora e Caratinga (MG), Volta Redonda (RJ): códigos públicos do IBGE
ESTADOS = {
    # cidade: [nome, uf, conexões, provedores, % fibra, provedores, reclamações]
    # provedor: [índice, ‰, % fibra, Mbps, crescimento ‰, nota, _, conexões, reclamações, assuntos]
    'MG.json': {'fonte': 'Anatel', 'mes': '2026-10', 'p': ['VERO', 'ZAMIX', 'PEQUENO'],
                'c': {JF: ['Juiz de Fora', 'MG', 1000, 3, 60, [[0, 600, 80, 400, 0, 'A', 0, 600, 12, 'q40'], [1, 300, 30, 300, 1000, '', 0, 300, -1, ''],
                                                                [2, 100, 100, 0, -500, '', 0, 100, -1, '']], 777],
                      CA: ['Caratinga', 'MG', 200, 1, 100, [[0, 1000, 100, 200, 3001, 'C', 0, 200, 4, 'c50']], -1]}},
    'RJ.json': {'fonte': 'Anatel', 'mes': '2026-10', 'p': ['ZAMIX'],
                'c': {VR: ['Volta Redonda', 'RJ', 500, 2, 100, [[0, 1000, 100, 600, 100, '', 0, 500, 3, 'c100']], 10]}},
}


def montar(estados=ESTADOS):
    pasta = tempfile.mkdtemp()
    for f, d in estados.items():
        json.dump(d, open(os.path.join(pasta, f), 'w', encoding='utf-8'), ensure_ascii=False)
    return pasta


def linha(d, k, nome):
    r = d['c'][k]
    return {d['p'][t[0]]: t for t in r[5]}[nome], r


def main():
    pasta = montar()
    try:
        d = R.resumir(pasta)
        assert set(d) == {'fonte', 'mes', 'p', 'c'} and d['mes'] == '2026-10' and set(d['c']) == {'MG', 'RJ', 'BR'}, d.keys()
        # Minas: duas cidades somadas; o total é o das cidades inteiras
        mg = d['c']['MG']
        assert mg[:5] == ['Minas Gerais', 'MG', 1200, 3, 67] and mg[6:] == [777, 1000, 2], mg   # fibra 60% de 1000 e 100% de 200
        vero, _ = linha(d, 'MG', 'VERO')
        # Vero: 800 conexões (667‰ de 1200), fibra (80×600 + 100×200)/800 = 85%, Mbps (400×600 + 200×200)/800 = 350
        # crescimento: hoje 800, há 6 meses 600 + 200/4,001 = 650 → +231‰; nota A (100) em 600 e C (60) em 200 → 90
        # reclamações das duas cidades (12 + 4), todas conhecidas
        assert vero[1:12] == [667, 85, 350, 231, '', 0, 800, 16, '', 90, 800], vero
        peq, _ = linha(d, 'MG', 'PEQUENO')
        assert peq[3] == 0 and peq[4] == -500 and peq[8] == -1 and peq[10] is None and peq[11] == 0, ('sem Mbps, sem nota, sem reclamação', peq)
        # Brasil: as três cidades; a Zamix soma Minas e Rio
        br = d['c']['BR']
        assert br[0] == 'Brasil' and br[2] == 1700 and br[8] == 3 and br[6] == 787 and br[7] == 1500, br
        z, _ = linha(d, 'BR', 'ZAMIX')
        # 800 conexões (471‰ de 1700); fibra (30×300 + 100×500)/800 = 74; Mbps (300×300 + 600×500)/800 = 488
        # há 6 meses: 300/2 + 500/1,1 = 604,5 → +323‰; reclamações só de Volta Redonda (3, em 500 conexões)
        assert z[1:12] == [471, 74, 488, 323, '', 0, 800, 3, '', None, 500], z
        assert [d['p'][t[0]] for t in br[5]] == ['VERO', 'ZAMIX', 'PEQUENO'], 'os provedores vêm em ordem de conexões'
        # o arquivo gravado é o mesmo que a conta devolve
        assert R.main(['--pasta', pasta]) == 0
        assert json.load(open(os.path.join(pasta, 'resumo.json'), encoding='utf-8')) == d
        # estados em meses diferentes: para, nada é gravado
        outro = dict(ESTADOS); outro['RJ.json'] = dict(ESTADOS['RJ.json'], mes='2026-09')
        p2 = montar(outro)
        try:
            R.resumir(p2); assert False, 'meses misturados deviam parar'
        except SystemExit as e:
            assert 'meses diferentes' in str(e), e
        shutil.rmtree(p2)
        # no máximo 30 provedores por estado
        muitos = {'SP.json': {'fonte': 'Anatel', 'mes': '2026-10', 'p': ['P%02d' % i for i in range(40)],
                              'c': {'3550308': ['São Paulo', 'SP', 4000, 40, 50, [[i, 25, 50, 100, 0, '', 0, 100 - i, -1, ''] for i in range(40)], -1]}}}
        p3 = montar(muitos)
        sp = R.resumir(p3)['c']['SP']
        assert len(sp[5]) == 30 and sp[3] == 40, (len(sp[5]), sp[3])
        shutil.rmtree(p3)
    finally:
        shutil.rmtree(pasta)
    print('ok: Minas, Rio e o Brasil somados; Vero em Minas com nota', vero[10], 'e a Zamix no Brasil com', z[7], 'conexões')


if __name__ == '__main__':
    main()
