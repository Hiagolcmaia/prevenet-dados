"""PreveNet · velocidade medida por rede (M-Lab Monthly Stats).

Lê os arquivos mensais públicos do Measurement Lab (mediana dos testes NDT por país, cidade e rede/ASN) e grava:
  dados/mlab/br-cidades.json      (todas as cidades da lista da Anatel, até 15 redes com 30+ testes cada)
  dados/mlab/mundo.json           (todos os países com testes, o Brasil incluído, até 12 redes cada)
  dados/mlab/cidades/<PAÍS>.json  (fora do Brasil: as 1.000 cidades com mais testes de cada país, até 10 redes)
Guardar mais redes por cidade faz provedores regionais (ex.: Zamix em Juiz de Fora) aparecerem.
Uso:  python pipeline/mlab_mensal.py            (pega o mês mais recente do manifesto)
Precisa: pip install requests pandas pyarrow
"""
import io, json, os, re, sys, unicodedata
import requests
import pandas as pd

BUCKET = 'https://storage.googleapis.com/mlab-sandbox-iqb-us-central1/'
AQUI = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(AQUI, '..', 'dados', 'mlab')
PULA = {13335, 22616, 53813, 36183, 9009, 49981, 24940, 60068}  # VPN, nuvem e redes que não são provedor de casa
MIN_N = 30          # testes mínimos de uma rede numa cidade para entrar
MAX_BR = 15         # redes por cidade no Brasil
MAX_PAIS = 12       # redes por país (mundo.json)
MAX_CID = 10        # redes por cidade fora do Brasil
CIDADES_POR_PAIS = 1000


def norm(s):
    s = unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def limpa(n):
    n = re.sub(r'\b(s\.?\s?/?a\.?|ltda\.?|eireli|epp|me|ltd|inc|llc)\b\.?', '', str(n or ''), flags=re.I)
    n = re.sub(r'telecomunica[cç][oõ]es', 'Telecom', n, flags=re.I)
    return re.sub(r'\s{2,}', ' ', re.sub(r'[\s,.\-–]+$', '', n)).strip()[:34]


def ultimo_mes():
    man = requests.get(BUCKET + 'manifest/v0/manifest.json', timeout=60).json()
    txt = json.dumps(man)
    meses = sorted(set(re.findall(r'cache/v1/(\d{8}T000000Z)/(\d{8}T000000Z)/', txt)))
    if not meses:
        raise SystemExit('manifesto sem meses')
    return meses[-1]


def ler(ini, fim, nome):
    url = BUCKET + 'cache/v1/%s/%s/%s/data.parquet' % (ini, fim, nome)
    df = pd.read_parquet(io.BytesIO(requests.get(url, timeout=600).content))
    return limpa_cols(df, nome)


def limpa_cols(df, nome):
    # o arquivo de downloads não deve trazer colunas de upload (e vice-versa); se trouxer, o merge duplicaria os nomes
    tira = 'upload_' if nome.startswith('downloads') else 'download_'
    return df.drop(columns=[c for c in df.columns if c.startswith(tira)], errors='ignore')


def main():
    ini, fim = ultimo_mes()
    mes = ini[:4] + '-' + ini[4:6]
    fonte = 'M-Lab Monthly Stats (NDT), %s' % mes
    d = ler(ini, fim, 'downloads_by_country_city_asn'); u = ler(ini, fim, 'uploads_by_country_city_asn')
    d = d[d.country_code == 'BR']; u = u[u.country_code == 'BR']
    m = d.merge(u[['subdivision1_iso_code', 'city', 'asn', 'sample_count', 'upload_p50']].rename(columns={'sample_count': 'n_up'}), how='left', on=['subdivision1_iso_code', 'city', 'asn'])
    cidades = json.load(open(os.path.join(AQUI, '..', 'dados', 'anatel', 'cidades.json'), encoding='utf-8'))
    quero = {norm(c[1]) + '|' + c[2]: c[1] + '|' + c[2] for c in cidades}
    br, nomes = {}, {}
    for _, r in m.iterrows():
        uf = str(r.subdivision1_iso_code or '').replace('BR-', '')
        k = quero.get(norm(r.city) + '|' + uf)
        if not k or r.sample_count < MIN_N or int(r.asn) in PULA:
            continue
        up = int(round(r.upload_p50)) if pd.notna(r.upload_p50) and (r.n_up or 0) >= 20 else None
        br.setdefault(k, []).append([int(r.asn), int(r.sample_count), int(round(r.download_p50)), up, int(round(r.latency_p50))])
        nomes[str(int(r.asn))] = limpa(r.as_name)
    for k in br:
        br[k] = sorted(br[k], key=lambda x: -x[1])[:MAX_BR]
    os.makedirs(OUT, exist_ok=True)
    usados = {str(x[0]) for v in br.values() for x in v}
    json.dump({'fonte': fonte, 'mes': mes, 'asn': {a: nomes[a] for a in usados}, 'cidades': br}, open(os.path.join(OUT, 'br-cidades.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    dc = ler(ini, fim, 'downloads_by_country_asn'); uc = ler(ini, fim, 'uploads_by_country_asn')
    mc = dc.merge(uc[['country_code', 'asn', 'sample_count', 'upload_p50']].rename(columns={'sample_count': 'n_up'}), how='left', on=['country_code', 'asn'])
    tot = mc.groupby('country_code').sample_count.sum().sort_values(ascending=False)
    paises, nomes_w = {}, {}
    for cc in [c for c in tot.index if isinstance(c, str) and c]:   # todos os países com testes (o Brasil também: é o nível país da resposta)
        g = mc[(mc.country_code == cc) & (mc.sample_count >= 100) & (~mc.asn.isin(PULA))].sort_values('sample_count', ascending=False).head(MAX_PAIS)
        paises[cc] = [[int(r.asn), int(r.sample_count), int(round(r.download_p50)), int(round(r.upload_p50)) if pd.notna(r.upload_p50) and (r.n_up or 0) >= 50 else None, int(round(r.latency_p50))] for _, r in g.iterrows()]
        for _, r in g.iterrows():
            nomes_w[str(int(r.asn))] = limpa(r.as_name)
    # cidades fora do Brasil (o site usa quando a pessoa está em outro país)
    dw = ler(ini, fim, 'downloads_by_country_city_asn'); uw = ler(ini, fim, 'uploads_by_country_city_asn')
    dw = dw[(dw.country_code != 'BR') & (dw.sample_count >= MIN_N) & (~dw.asn.isin(PULA))]
    mw = dw.merge(uw[['country_code', 'subdivision1_iso_code', 'city', 'asn', 'sample_count', 'upload_p50']].rename(columns={'sample_count': 'n_up'}), how='left', on=['country_code', 'subdivision1_iso_code', 'city', 'asn'])
    os.makedirs(os.path.join(OUT, 'cidades'), exist_ok=True)
    n_paises = 0
    for cc, g in mw.groupby('country_code'):
        if not cc or not isinstance(cc, str):
            continue
        cid_tot = g.groupby(['city', 'subdivision1_name']).sample_count.sum().sort_values(ascending=False).head(CIDADES_POR_PAIS)
        out, nm = {}, {}
        for (city, reg), _ in cid_tot.items():
            if not city:
                continue
            gg = g[(g.city == city) & (g.subdivision1_name == reg)].sort_values('sample_count', ascending=False).head(MAX_CID)
            out[str(city) + '|' + str(reg or '')] = [[int(r.asn), int(r.sample_count), int(round(r.download_p50)), int(round(r.upload_p50)) if pd.notna(r.upload_p50) and (r.n_up or 0) >= 20 else None, int(round(r.latency_p50))] for _, r in gg.iterrows()]
            for _, r in gg.iterrows():
                nm[str(int(r.asn))] = limpa(r.as_name)
        if out:
            json.dump({'fonte': fonte, 'mes': mes, 'pais': cc, 'asn': nm, 'cidades': out}, open(os.path.join(OUT, 'cidades', cc + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
            n_paises += 1
    # mundo.json por último: leva a lista de países que têm arquivo de cidades (o site só pede o que existe)
    com_cid = sorted(f[:-5] for f in os.listdir(os.path.join(OUT, 'cidades')) if f.endswith('.json'))
    json.dump({'fonte': fonte, 'mes': mes, 'asn': nomes_w, 'paises': paises, 'testes': {cc: int(tot[cc]) for cc in paises}, 'com_cidades': com_cid}, open(os.path.join(OUT, 'mundo.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('M-Lab', mes, len(br), 'cidades no Brasil,', len(paises), 'países,', n_paises, 'países com cidades')


if __name__ == '__main__':
    main()
