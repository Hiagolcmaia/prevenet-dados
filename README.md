# PreveNet · dados abertos de internet fixa

Dados abertos sobre a internet de casa, já limpos e prontos para usar em mapas e rankings, para o Brasil inteiro e para os outros países. São os dados que o [PreveNet](https://prevenet.pages.dev) usa para mostrar a melhor internet de cada rua e bairro.

Este repositório tem **só os dados abertos e as rotinas que os atualizam**. O site do PreveNet (mapa, teste de velocidade, ranking, PreveNet Pro) fica em outro lugar e não está aqui.

## O que tem aqui

| Pasta | O que é | Fonte | Atualiza |
|---|---|---|---|
| `dados/anatel/<UF>.json` | provedores de internet fixa de cada município, com acessos, tecnologia, reclamações e qualidade | Anatel (dados abertos) | todo mês |
| `dados/anatel/cidades.json` | lista dos municípios com dados | Anatel | todo mês |
| `dados/mlab/br-cidades.json` | velocidade medida por rede (ASN) em cada cidade do Brasil: download, upload e latência típicos | Measurement Lab (M-Lab) | todo mês |
| `dados/mlab/mundo.json` | velocidade medida por rede em cada país | M-Lab | todo mês |
| `dados/mlab/cidades/<PAÍS>.json` | velocidade medida por rede nas cidades com mais testes de cada país | M-Lab | todo mês |
| `dados/bairros/<código IBGE>.json` | contorno aproximado dos bairros de cada município, feito com os endereços do Censo 2022 | IBGE (CNEFE 2022) | quando o IBGE publicar um cadastro novo |
| `dados/provedores/asn.json` | nome comercial de cada rede (ASN), para mostrar "Zamix" em vez da razão social | curadoria do PreveNet | quando precisa |
| `dados/paises/capacidades.json` | o que existe em cada país, em cada nível (rua, bairro, cidade, país): as fontes com a ficha de cada uma (nível, data, frequência, licença, uso comercial, cobertura, amostra mínima, arquivo), o medido antes do declarado, se o programa é vendido no país e problemas típicos (falta de luz, franquia, CGNAT, satélite, horário de pico). Só entram fontes com licença conferida | pesquisa por país do PreveNet | quando entra uma fonte nova |

Os arquivos são publicados em `https://prevenet-dados.pages.dev/` com a mesma estrutura da pasta `dados/` (por exemplo, `https://prevenet-dados.pages.dev/anatel/MG.json`).

## Como é atualizado

- `.github/workflows/dados-mensais.yml`: todo dia 9, lê os arquivos do mês da Anatel e do M-Lab e grava aqui.
- `.github/workflows/bairros-brasil.yml`: desenha os bairros de todos os municípios, um estado por job. Rode em Actions > bairros-brasil > Run workflow.
- `pipeline/`: as rotinas em Python. `tests/`: testes com dados de exemplo, sem internet.

```bash
pip install -r pipeline/requirements.txt
python tests/test_anatel_mensal.py && python tests/test_mlab_mensal.py
```

## Uso dos dados

Os números vêm de fontes públicas e seguem as condições de uso de cada uma (Anatel, M-Lab, IBGE). Ao reutilizar, cite a fonte original e o PreveNet. Os dados não têm IP, endereço nem nada que identifique uma pessoa: são totais e medianas por município, rede e cidade.

O código deste repositório está aberto para leitura e sugestões; ele não vem com licença de reúso.

---

**English:** open data about home broadband (providers per municipality from Brazil's regulator Anatel, measured speed per network from M-Lab for every country, and neighborhood outlines from Brazil's 2022 census addresses), refreshed monthly by GitHub Actions and served at `https://prevenet-dados.pages.dev/`.
