# stf-petsinicias

Download em lote de peças (petições iniciais) de processos do Supremo Tribunal Federal. O projeto recebe uma planilha com números de incidente, raspa a página de cada processo no visualizador eletrônico do STF (`ConsultarProcessoEletronico.jsf`), seleciona a melhor peça disponível e baixa o PDF correspondente.

A raspagem é feita através do [BrightData Web Unlocker](https://brightdata.com/products/web-unlocker), que contorna o CAPTCHA e a proteção anti-bot do site do STF.

## Como funciona

Para cada número de incidente, o `batch_download_peticoes.py` faz duas requisições via API do BrightData: primeiro busca a página HTML do processo e, dentro da árvore de documentos, escolhe o melhor link por ordem de prioridade — "Petição inicial", depois variações de "Volume 1" e, como último recurso, "Inteiro teor do acórdão"; em seguida baixa o PDF apontado por esse link. O processamento roda em paralelo (10 workers), com retentativas para erros de rede, páginas truncadas, PDFs vazios e respostas que vêm como HTML em vez de PDF. Processos sem peça acessível ("Visualização restrita", "Documento excluído", "Ausência de peça eletrônica") são marcados com um arquivo `_restricted.txt` em vez de PDF.

## Estrutura

```
stf-petsinicias/
├── scripts/
│   ├── batch_download_peticoes.py   # script principal — download em lote
│   ├── check_missing.py             # incidentes da planilha ainda sem PDF
│   ├── check_restricted.py          # reprocessa os marcados como restritos
│   ├── debug_downloader.py          # testa o download de incidentes isolados
│   └── generate_report.py           # consolida erros e restrições num xlsx
├── data/
│   └── controle_incidentes_baixar.xlsx   # planilha de entrada (coluna `numero`)
├── downloads/   # PDFs baixados e marcadores _restricted.txt (não versionado)
├── debug/       # HTML salvo para depuração de falhas (não versionado)
├── reports/     # CSVs e xlsx de erro gerados (não versionado)
└── logs/        # batch_download.log (não versionado)
```

## Pré-requisitos

- Python 3.11 ou superior e o gerenciador [uv](https://docs.astral.sh/uv/).
- Uma conta no BrightData com a zona `web_unlocker1` ativa e o respectivo token de API.
- O certificado SSL do BrightData (porta 33335), caso vá usar a rede de proxy diretamente — instruções no diretório `brightdata_ssl/` (não versionado).

## Configuração

Instale as dependências e configure o token da API:

```bash
uv sync
cp .env.example .env
```

Em seguida, edite o `.env` e preencha `BRIGHTDATA_TOKEN` com o token real. O arquivo `.env` está no `.gitignore` e nunca é enviado ao repositório — o token não fica versionado.

## Uso

O fluxo típico tem quatro etapas. Primeiro, garanta que `data/controle_incidentes_baixar.xlsx` contém a coluna `numero` com os incidentes a baixar. Depois, rode o download em lote:

```bash
uv run scripts/batch_download_peticoes.py
```

Os PDFs caem em `downloads/`. Para verificar o que ficou faltando e reprocessar os casos restritos:

```bash
uv run scripts/check_missing.py      # lista incidentes da planilha sem PDF
uv run scripts/check_restricted.py   # tenta novamente os marcados como restritos
```

Por fim, gere o relatório consolidado de erros e restrições:

```bash
uv run scripts/generate_report.py    # escreve reports/relatorio_erros_restritos.xlsx
```

O `debug_downloader.py` serve para investigar incidentes específicos de forma isolada, salvando o HTML retornado em `debug/` — útil quando um download falha por motivo não óbvio.
