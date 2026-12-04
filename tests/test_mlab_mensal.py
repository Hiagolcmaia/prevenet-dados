"""Teste do pipeline do M-Lab com dados sintéticos (rode: python tests/test_mlab_mensal.py)."""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import pandas as pd
import mlab_mensal as M


def falso(nome):
    rows = []
    def add(cc, sub, subn, city, asn, name, n, d):
        rows.append(dict(country_code=cc, subdivision1_iso_code=sub, subdivision1_name=subn, city=city, asn=asn, as_name=name, sample_count=n, download_p50=d, upload_p50=d / 3, latency_p50=12.0))
    redes = [(28258, 'Powerline Internet', 2105), (26599, 'TELEFONICA BRASIL S.A', 791), (28573, 'CLARO S.A.', 546), (7738, 'Telemar Norte Leste S.A.', 471),
             (18881, 'TELEFONICA BRASIL S.A', 457), (22085, 'Claro S.A', 267), (28171, 'S. O. do Brasil Telecomunicacoes Ltda', 64), (999, 'Tiny ISP', 12)]
    for i, (asn, name, n) in enumerate(redes):
        add('BR', 'BR-MG', 'Minas Gerais', 'Juiz de Fora', asn, name, n, 100 + i)
    add('AR', 'AR-B', 'Buenos Aires', 'La Plata', 10318, 'Telecom Argentina', 500, 80)
    add('US', 'US-CA', 'California', 'Fresno', 7922, 'Comcast Cable', 900, 300)
    df = pd.DataFrame(rows)
    if 'city' not in nome:
        df = df.groupby(['country_code', 'asn', 'as_name'], as_index=False).agg(sample_count=('sample_count', 'sum'), download_p50=('download_p50', 'mean'), upload_p50=('upload_p50', 'mean'), latency_p50=('latency_p50', 'mean'))
    return M.limpa_cols(df, nome)


def main():
    tmp = tempfile.mkdtemp()
    os.makedirs(os.path.join(tmp, 'dados', 'anatel')); os.makedirs(os.path.join(tmp, 'pipeline'))
    json.dump([["3136702", "Juiz de Fora", "MG"]], open(os.path.join(tmp, 'dados', 'anatel', 'cidades.json'), 'w'))
    M.AQUI = os.path.join(tmp, 'pipeline'); M.OUT = os.path.join(tmp, 'dados', 'mlab')
    M.ultimo_mes = lambda: ('20261001T000000Z', '20261101T000000Z')
    M.ler = lambda ini, fim, nome: falso(nome)
    M.main()
    br = json.load(open(os.path.join(M.OUT, 'br-cidades.json')))
    jf = br['cidades']['Juiz de Fora|MG']
    assert any(r[0] == 28171 for r in jf), 'a Zamix (AS28171, 64 testes) precisa aparecer em Juiz de Fora'
    assert not any(r[0] == 999 for r in jf), 'rede com menos de 30 testes fica de fora'
    mundo = json.load(open(os.path.join(M.OUT, 'mundo.json')))
    assert mundo['com_cidades'] == ['AR', 'US'], mundo['com_cidades']
    # o Brasil também entra no país (é o nível país da resposta "a melhor internet daqui"), sem as redes com menos de 100 testes
    assert 'BR' in mundo['paises'] and mundo['paises']['BR'][0][0] == 28258 and not any(r[0] == 999 for r in mundo['paises']['BR']), mundo['paises'].get('BR')
    assert 'BR' not in mundo['com_cidades'], 'as cidades do Brasil ficam no br-cidades.json'
    print('ok:', len(jf), 'redes em Juiz de Fora; países com cidades', mundo['com_cidades'])
    shutil.rmtree(tmp)


if __name__ == '__main__':
    main()
