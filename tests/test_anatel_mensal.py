"""Teste do pipeline da Anatel com um zip sintético no formato dos dados abertos (rode: python tests/test_anatel_mensal.py)."""
import io, json, os, sys, tempfile, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import anatel_mensal as A

HEAD = 'Ano;Mês;Grupo Econômico;Empresa;CNPJ;Porte da Prestadora;UF;Município;Código IBGE Município;Faixa de Velocidade;Velocidade;Tecnologia;Meio de Acesso;Tipo de Pessoa;Tipo de Produto;Acessos'
def linhas():
    out = [HEAD]
    provs = [('VERO', 'VERO S.A.', 110000), ('OI', 'OI S.A.', 32000), ('TELEFONICA', 'TELEFONICA BRASIL S.A.', 28000), ('TELECOM AMERICAS', 'CLARO S.A.', 25000),
             ('TELECOM ITALIA', 'TIM S.A.', 7000), ('OUTROS', 'VIRTUAL TELECOM LTDA', 6800), ('OUTROS', 'POWERLINE INTERNET LTDA', 6000), ('OUTROS', 'Zamix Multiplay Telecomunicacoes Ltda', 4100)]
    provs += [('OUTROS', 'PROVEDOR %02d LTDA' % i, 900 - i * 40) for i in range(10)]
    for (ano, mes, fator) in ((2026, 9, 1.0), (2026, 3, 0.8)):
        for g, e, n in provs:
            n2 = int(n * (fator if 'Zamix' not in e else (1.0 if mes == 9 else 0.5)))
            out.append('%d;%d;%s;%s;00000000000000;Pequeno Porte;MG;Juiz de Fora;3136702;> 34Mbps;%s;FTTH;Fibra;Pessoa Física;Internet;%d' % (ano, mes, g, e, '500', n2 // 2))
            out.append('%d;%d;%s;%s;00000000000000;Pequeno Porte;MG;Juiz de Fora;3136702;> 34Mbps;%s;Cable Modem;Cabo Coaxial;Pessoa Física;Internet;%d' % (ano, mes, g, e, '200', n2 - n2 // 2))
    out.append('2026;9;OUTROS;Zamix Multiplay Telecomunicacoes Ltda;0;PP;RJ;Volta Redonda;3306305;> 34Mbps;600;FTTH;Fibra;PF;Internet;33000')
    out.append('2026;9;TELEFONICA;TELEFONICA BRASIL S.A.;0;GP;RJ;Volta Redonda;3306305;> 34Mbps;300;FTTH;Fibra;PF;Internet;22000')
    out.append('2026;3;OUTROS;Zamix Multiplay Telecomunicacoes Ltda;0;PP;RJ;Volta Redonda;3306305;> 34Mbps;600;FTTH;Fibra;PF;Internet;30000')
    # a Anatel também conta acessos nas lagoas Mirim e dos Patos (códigos 4300001 e 4300002, que não são município)
    out.append('2026;9;OUTROS;PROVEDOR DA LAGOA LTDA;0;PP;RS;Lagoa Mirim;4300001;> 34Mbps;100;Rádio;Radio;PF;Internet;12')
    out.append('2026;9;OUTROS;PROVEDOR DA LAGOA LTDA;0;PP;RS;Lagoa dos Patos;4300002;> 34Mbps;100;Rádio;Radio;PF;Internet;7')
    return '\n'.join(out) + '\n'

def main():
    tmp = tempfile.mkdtemp()
    zp = os.path.join(tmp, 'a.zip')
    with zipfile.ZipFile(zp, 'w') as z:
        z.writestr('Acessos_Banda_Larga_Fixa_2026.csv', '﻿' + linhas())
        z.writestr('Acessos_Banda_Larga_Fixa_2019.csv', HEAD + '\n2019;1;OI;OI;0;GP;MG;Juiz de Fora;3136702;x;10;ADSL;Cabo Metálico;PF;Internet;99999\n')
    pasta = os.path.join(tmp, 'anatel'); os.makedirs(pasta)
    # arquivo antigo com selo da Vero e reclamações (precisam ser mantidos)
    json.dump({'fonte': 'x', 'mes': '2026-06', 'p': ['VERO', 'OI'], 'c': {'3136702': ['Juiz de Fora', 'MG', 1, 2, 50, [[0, 500, 90, 400, 10, 'A', 88, 1, 123, 'q40c30'], [1, 500, 10, 50, -5, 'C', 60, 1, 99, 'c50']], 777]}}, open(os.path.join(pasta, 'MG.json'), 'w'))
    A.main(['--zip', zp, '--saida', pasta, '--max-prov', '15'])
    mg = json.load(open(os.path.join(pasta, 'MG.json'), encoding='utf-8'))
    jf = mg['c']['3136702']; nomes = [mg['p'][t[0]] for t in jf[5]]
    assert jf[0] == 'Juiz de Fora' and jf[3] == 18 and len(jf[5]) == 15, jf[:5]
    assert 'Zamix Multiplay Telecomunicacoes Ltda' in nomes, nomes
    z = [t for t in jf[5] if mg['p'][t[0]].startswith('Zamix')][0]
    assert z[4] == 1000, ('crescimento da Zamix (dobrou)', z)
    vero = [t for t in jf[5] if mg['p'][t[0]] == 'VERO'][0]
    assert vero[5] == 'A' and vero[8] == 123 and jf[6] == 777, ('selo e reclamações mantidos', vero, jf[6])
    assert vero[2] == 50 and vero[3] == 350, ('fibra 50% e velocidade média 350', vero)
    rj = json.load(open(os.path.join(pasta, 'RJ.json'), encoding='utf-8'))['c']['3306305']
    assert rj[5][0][1] == 600 and rj[5][0][4] == 100, rj
    idx = json.load(open(os.path.join(pasta, 'index.json')))
    assert idx['mes'] == '2026-09' and idx['cidades'] == 2, idx
    assert not os.path.exists(os.path.join(pasta, 'RS.json')), 'as lagoas (4300001 e 4300002) não são município: ficam de fora'
    print('ok: Juiz de Fora com', len(jf[5]), 'provedores, Zamix incluída; mês', idx['mes'])

if __name__ == '__main__':
    main()
