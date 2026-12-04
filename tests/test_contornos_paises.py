"""Testes do contorno de reserva de cada país (pipeline/contornos_paises.py), sem internet.
Rode: python tests/test_contornos_paises.py"""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import contornos_paises as K


def pais(a2, a2eh, nome, pt, coords, tipo='Polygon', admin=None):
    return {'type': 'Feature', 'properties': {'ISO_A2': a2, 'ISO_A2_EH': a2eh, 'NAME': nome, 'NAME_PT': pt, 'ADMIN': admin or nome},
            'geometry': {'type': tipo, 'coordinates': coords}}


Q = [[[49.0001, 40.0004], [50.12345, 40.0], [50.1, 41.0], [49.0, 41.0], [49.0001, 40.0004]]]
NE = {'type': 'FeatureCollection', 'features': [
    pais('AZ', 'AZ', 'Azerbaijan', 'Azerbaijão', Q),
    pais('-99', 'FR', 'France', 'França', [Q, [[[-53, 4], [-52, 4], [-52, 5], [-53, 4]]]], 'MultiPolygon'),   # o código vem do ISO_A2_EH
    pais('-99', '-99', 'Somaliland', 'Somalilândia', Q),                                                       # sem código: fica de fora
    pais('AU', 'AU', 'Australia', 'Austrália', Q),
    pais('-99', 'AU', 'Indian Ocean Ter.', 'Territórios do Oceano Índico', Q, admin='Indian Ocean Territories'),   # mesma sigla: outra parte do país
    pais('VA', 'VA', 'Vatican', 'Vaticano', [[[12.45, 41.9], [12.4501, 41.9], [12.4502, 41.9], [12.45, 41.9]]]),     # degenera no arredondamento: fica de fora
]}

CASOS = []


def caso(f):
    CASOS.append(f)
    return f


@caso
def teste_monta_um_arquivo_por_pais():
    p = K.montar(NE)
    assert sorted(p) == ['AU', 'AZ', 'FR'], sorted(p)
    az = p['AZ']['features'][0]
    assert az['properties'] == {'name': 'Azerbaijão', 'cc': 'AZ', 'parte': 'Azerbaijan'}, az['properties']
    assert az['geometry']['coordinates'][0][1] == [50.123, 40.0], 'coordenadas em 3 casas'
    assert az['geometry']['coordinates'][0][0] == az['geometry']['coordinates'][0][-1], 'anel fechado'
    assert p['FR']['features'][0]['geometry']['type'] == 'MultiPolygon'
    assert len(p['AU']['features']) == 2, 'as duas partes da Austrália'
    assert 'domínio público' in p['AZ']['fonte']


@caso
def teste_grava_e_apaga_o_que_saiu():
    pasta = tempfile.mkdtemp()
    try:
        open(os.path.join(pasta, 'ZZ.json'), 'w').write('{}')   # país que não existe mais no Natural Earth
        K.gravar(K.montar(NE), pasta)
        assert sorted(os.listdir(pasta)) == ['AU.json', 'AZ.json', 'FR.json'], os.listdir(pasta)
        d = json.load(open(os.path.join(pasta, 'AZ.json'), encoding='utf-8'))
        assert d['type'] == 'FeatureCollection' and d['features'][0]['properties']['cc'] == 'AZ'
    finally:
        shutil.rmtree(pasta)


@caso
def teste_natural_earth_quebrado_nao_grava_nada():
    arq = tempfile.mktemp(suffix='.geojson')
    json.dump(NE, open(arq, 'w'))
    antes = sorted(os.listdir(K.SAIDA)) if os.path.isdir(K.SAIDA) else []
    try:
        assert K.main(['--ne', arq]) == 1, 'com só 3 países, nada é gravado'
        assert (sorted(os.listdir(K.SAIDA)) if os.path.isdir(K.SAIDA) else []) == antes
    finally:
        os.remove(arq)


def main():
    falhas = 0
    for f in CASOS:
        try:
            f(); print('ok   ', f.__name__)
        except AssertionError as e:
            falhas += 1; print('FALHA', f.__name__, str(e)[:400])
    print('\n%d testes, %d falhas' % (len(CASOS), falhas))
    sys.exit(1 if falhas else 0)


if __name__ == '__main__':
    main()
