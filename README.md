# PreveNet · dados abertos de internet fixa

Dados abertos sobre a internet de casa, já limpos e prontos para usar em mapas e rankings, para o Brasil inteiro e para os outros países. São os dados que o [PreveNet](https://prevenet.pages.dev) usa para mostrar a melhor internet de cada rua e bairro.

Este repositório tem **só os dados abertos e as rotinas que os atualizam**. O site do PreveNet (mapa, teste de velocidade, ranking, PreveNet Vigia) fica em outro lugar e não está aqui.

## O que tem aqui

| Pasta | O que é | Fonte | Atualiza |
|---|---|---|---|
| `dados/anatel/<UF>.json` | provedores de internet fixa de cada município, com acessos, tecnologia, reclamações e qualidade | Anatel (dados abertos) | todo mês |
| `dados/anatel/cidades.json` | lista dos municípios com dados | Anatel | todo mês |
| `dados/anatel/resumo.json` | os mesmos números somados por estado e no Brasil (conexões, reclamações; fibra, velocidade dos planos e nota de qualidade pesadas pelas conexões), no formato de um arquivo de estado | Anatel, somada por `pipeline/anatel_resumo.py` | todo mês |
| `dados/mlab/br-cidades.json` | velocidade medida por rede (ASN) em cada cidade do Brasil: download, upload e latência típicos | Measurement Lab (M-Lab) | todo mês |
| `dados/mlab/mundo.json` | velocidade medida por rede em cada país (o Brasil incluído) | M-Lab | todo mês |
| `dados/mlab/cidades/<PAÍS>.json` | velocidade medida por rede nas cidades com mais testes de cada país | M-Lab | todo mês |
| `dados/bairros/<código IBGE>.json` | contorno aproximado dos bairros de cada município, feito com os endereços do Censo 2022 | IBGE (CNEFE 2022) | quando o IBGE publicar um cadastro novo |
| `dados/provedores/asn.json` | nome comercial de cada rede (ASN), para mostrar "Zamix" em vez da razão social | curadoria do PreveNet | quando precisa |
| `dados/paises/contornos/<PAÍS>.json` | o contorno de cada país (código ISO de duas letras), a reserva do site quando o OpenStreetMap não devolve o contorno do país (como no Azerbaijão e na Palestina) ou está fora do ar | Natural Earth 1:50m, domínio público (`pipeline/contornos_paises.py`) | quando o Natural Earth publicar versão nova |
| `dados/paises/capacidades.json` | o que existe em cada país, em cada nível (rua, bairro, cidade, estado, país): as fontes com a ficha de cada uma (nível, data, frequência, licença, uso comercial, cobertura, amostra mínima, arquivo), o medido antes do declarado, se o programa é vendido no país e problemas típicos (falta de luz, franquia, CGNAT, satélite, horário de pico). Só entram fontes com licença conferida | pesquisa por país do PreveNet | quando entra uma fonte nova |

Os arquivos são publicados em `https://prevenet-dados.pages.dev/` com a mesma estrutura da pasta `dados/` (por exemplo, `https://prevenet-dados.pages.dev/anatel/MG.json`).

## Como é atualizado

- `.github/workflows/dados-mensais.yml`: todo dia 9, lê os arquivos do mês da Anatel e do M-Lab e grava aqui.
- `.github/workflows/bairros-brasil.yml`: desenha os bairros de todos os municípios, um estado por job. Rode em Actions > bairros-brasil > Run workflow.
- `pipeline/`: as rotinas em Python. `tests/`: testes com dados de exemplo, sem internet.

```bash
pip install -r pipeline/requirements.txt
python tests/test_anatel_mensal.py && python tests/test_anatel_resumo.py && python tests/test_mlab_mensal.py && python tests/test_conferir.py && python tests/test_contornos_paises.py
python pipeline/conferir.py                      # confere a pasta dados/ como está
```

## Como os dados são conferidos antes de publicar

Nenhum dado vai para o ar sem passar por `pipeline/conferir.py`. Se algo estiver errado, a rotina para, nada é gravado e o GitHub avisa por e-mail; o resumo da execução diz o que estava errado.

| Conferência | O que olha |
|---|---|
| Formato | as colunas e os tipos que o site espera em cada arquivo (Anatel, M-Lab, bairros, provedores, registro de países, contorno dos países: polígonos fechados, coordenadas possíveis, o código certo) |
| Faixas possíveis | velocidade e ping não negativos (e abaixo de 20 Gbps e 5 s), porcentagens entre 0 e 100, participações que somam no máximo 100%, nota de qualidade de A a E, meses entre 2019 e o mês atual, o mínimo de testes do M-Lab (30 por rede numa cidade, 100 num país), desenhos dos bairros dentro do Brasil |
| Somas que batem | a Anatel somada (`resumo.json`): cada estado com as cidades do arquivo dele, o Brasil com os estados, e a mesma conta feita de novo na hora dando o mesmo arquivo (se um estado mudou e o resumo não, nada é publicado) |
| Códigos oficiais | todo código de município tem 7 números, o estado certo e o dígito verificador do IBGE, e está na lista oficial de municípios (`pipeline/referencia/municipios_ibge.json`, baixada da API de localidades do IBGE a cada rodada) |
| Contagem | comparada com a versão publicada: se o número de cidades da Anatel cair mais de 2% (10% num estado), as cidades do M-Lab no Brasil mais de 30%, os testes mais de 50%, os países mais de 15% ou os municípios com bairros mais de 1%, ou se o mês voltar para trás, nada é publicado |
| Dado velho | aviso quando o dado mais novo da Anatel tem mais de 6 meses ou o do M-Lab mais de 3 (o site também avisa na tela) |

## Uso dos dados

Os números vêm de fontes públicas e seguem as condições de uso de cada uma (Anatel, M-Lab, IBGE; o contorno dos países é do Natural Earth, de domínio público). Ao reutilizar, cite a fonte original e o PreveNet. Os dados não têm IP, endereço nem nada que identifique uma pessoa: são totais e medianas por município, rede e cidade.

O código deste repositório está aberto para leitura e sugestões; ele não vem com licença de reúso.

---

**English:** open data about home broadband (providers per municipality from Brazil's regulator Anatel, measured speed per network from M-Lab for every country, and neighborhood outlines from Brazil's 2022 census addresses), refreshed monthly by GitHub Actions and served at `https://prevenet-dados.pages.dev/`.
