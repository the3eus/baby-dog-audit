# 🐾 Baby Dog Audit

Ferramenta **local** de auditoria operacional e financeira da Clínica Veterinária Baby Dog.
Compara os relatórios do **SimplesVet** com os da **Central de Saúde Petlove** e aponta lançamentos
ausentes, valores divergentes, possíveis duplicidades, cancelamentos inconsistentes e casos que
exigem revisão humana.

> **Somente leitura.** A ferramenta não altera nada no SimplesVet nem na Petlove, não pede senhas
> e não envia dados de pacientes para nenhum serviço externo.

---

## Status desta versão (0.2)

### ✅ Implementado e testado

| Área | O que funciona |
|---|---|
| **Conferência em massa** | Envio de vários PDFs de cada sistema de uma vez (Excel e CSV também); **cada formato novo é confirmado uma única vez**; registros repetidos entre arquivos contam uma vez; comparação só do período em comum; separação de atendimentos particulares; Extrato de glosa |
| Leitura de PDF | Tabelas com e sem bordas, várias páginas, células quebradas em linhas e relatórios em blocos; **soma lida conferida com o total impresso no PDF**; linhas não aproveitadas são mostradas; PDF digitalizado (imagem) é recusado com explicação |
| Importação | Upload de CSV (separador e codificação detectados automaticamente) e XLSX (escolha de aba); detecção automática da linha do cabeçalho; 4 perfis de importação; **mapeamento manual de colunas** com sugestões que precisam ser confirmadas; o último mapeamento de cada perfil é lembrado; explicação de quais informações faltam e por quê |
| Normalização | Nomes (acentos, maiúsculas, pontuação, títulos "Dr./Dra./M.V."), datas em vários formatos (incluindo o número de série das datas do Excel), valores em reais (`R$ 1.234,56`, `1234.56`, negativos, `(10,00)`), status e natureza do valor |
| Motor de auditoria | Pontuação ponderada (paciente, tutor, data, veterinário, procedimento, valor) com RapidFuzz; 4 níveis (forte, provável, incerta, nenhuma); **conciliação 1:1** (um registro nunca é pareado com vários); tolerância de datas e valores configurável; equivalência de procedimentos; detecção de ambiguidade; possíveis duplicidades; cancelamentos; glosas; diferença explicada por repasse + coparticipação, quando o arquivo traz essa coluna |
| Auditoria financeira | Separada da operacional; **valores só são comparados entre lançamentos da mesma natureza** (autorizado, recebimento, ajuste, comissão…) |
| Interface | Dashboard, Nova auditoria, Conferência (detalhe lado a lado com a linha original do arquivo), Revisão de divergências (individual e em lote), Histórico, Regras e equivalências. Tema escuro, layout que se adapta a telas pequenas |
| Revisão humana | Erro confirmado / Divergência justificada / Correspondência encontrada / Necessita investigação, com comentário; histórico que **só aceita inclusões** (uma decisão nunca é alterada; para mudar, registra-se uma nova) |
| Banco local | SQLite com importações, **linhas originais preservadas**, registros normalizados, auditorias (com cópia das regras usadas), ocorrências, revisões, equivalências |
| Exportação | Excel com aba de resumo + ocorrências (paciente, tutor, data, veterinário, serviço, valor de cada sistema, diferença, tipo de divergência, status da revisão) |
| Dados fictícios | Arquivos de demonstração em PDF, CSV e Excel cobrindo todos os cenários pedidos; aviso **"DADOS FICTÍCIOS"** em todas as telas e no Excel |
| Testes | Testes automatizados com pytest: normalização, leitura, mapeamento, motor, banco, exportação e abertura de todas as páginas da interface |

### 🧱 Apenas estrutura preparada (não implementado)

| Item | Onde está | Situação |
|---|---|---|
| Download automatizado (Playwright) no SimplesVet | `babydog_audit/integrations/simplesvet/downloader.py` | Interface definida; retorna `NotImplementedIntegration` |
| Download automatizado na Central Petlove | `babydog_audit/integrations/petlove/downloader.py` | Idem |
| Integração com n8n | `babydog_audit/integrations/n8n/webhook.py` | Idem |
| Relatórios periódicos / notificações | `babydog_audit/integrations/notifications/scheduler.py` | Idem |

### ⚠️ Limitações conhecidas

- **Nenhum arquivo real foi testado, nem PDF nem planilha.** O leitor de PDF foi testado com PDFs fictícios
  de vários desenhos; o primeiro PDF verdadeiro de cada sistema pode exigir ajuste. Os limites de pontuação foram calibrados com dados
  fictícios e devem ser revisados na primeira rodada com relatórios reais. Os nomes das colunas
  dos arquivos de demonstração são inventados.
- **O PDF do Relatório Financeiro da Petlove pode trazer só o total do mês.** Nesse caso, envie o Excel de
  "baixar relatório financeiro". Detalhes em [docs/pesquisa/petlove.md](docs/pesquisa/petlove.md).
- PDF digitalizado ou fotografado não é lido (não há OCR).
- Venda excluída no SimplesVet e atendimento cancelado na Petlove somem dos relatórios. Aparecem aqui como
  "ausente", e não como "cancelado".
- Na auditoria financeira, a data de um repasse costuma ser bem posterior à do atendimento. Para
  esse caso, aumente a tolerância de datas em *Regras e equivalências*.
- Feito para **uma estação de trabalho**. Não há login de usuários nem controle de acesso: quem
  abre o computador vê os dados.

---

## Requisitos

- Python **3.11 ou superior**
- Windows, macOS ou Linux. Não é necessário ter internet depois de instalar as dependências.

## Instalação

```bash
# 1. Na pasta do projeto, crie um ambiente virtual
python -m venv .venv

# 2. Ative o ambiente
#    Windows (PowerShell):  .venv\Scripts\Activate.ps1
#    Windows (cmd):         .venv\Scripts\activate.bat
#    macOS / Linux:         source .venv/bin/activate

# 3. Instale as dependências
pip install -r requirements.txt
```

No Windows, dê duplo clique em `iniciar_windows.bat`. **Não precisa ter Python instalado:** na primeira vez ele baixa um Python portátil oficial (3.12, pacote NuGet da python.org) para a pasta `python\` do projeto, instala as dependências ali dentro e abre o programa. Nada é instalado no Windows; apagar a pasta remove tudo.

**Windows sem Python instalado:** use a versão portátil. Rode `scripts/empacotar_windows.sh` em Linux ou macOS para gerar `dist/BabyDogAudit_Windows.zip`, que já traz o Python 3.12 e todas as dependências. No Windows, descompacte em Documentos e dê duplo clique em `INICIAR_BABY_DOG_AUDIT.bat`. Nada é instalado no computador.

## Executar

```bash
streamlit run app/main.py
```

O navegador abre em `http://localhost:8501`. O servidor só aceita conexões **da própria máquina**
e a coleta de estatísticas de uso do Streamlit está desligada (`.streamlit/config.toml`).

### Primeiro uso: demonstração

1. Abra **Conferência em massa (PDF)** e expanda *Ver uma demonstração com PDFs fictícios*.
2. Clique em **Conferir os PDFs fictícios**.
3. Explore **Conferência**, **Revisão de divergências**, **Histórico** e exporte o Excel.

Para gerar os arquivos fictícios de novo: `python scripts/gerar_dados_ficticios.py`.

### Conferência em massa com PDFs reais

1. **Exporte os relatórios do mesmo período.** Pode ser mais de um arquivo por sistema.
   - SimplesVet: **Vendas > Consulta Vendas**, filtre o período, ícone de impressora, opção **Detalhado**.
     A opção "Resumo" não serve. Passo a passo em [docs/pesquisa/simplesvet.md](docs/pesquisa/simplesvet.md).
   - Petlove: **Relatório Financeiro**, escolha ano e mês. Se o PDF trouxer só o total, use o Excel de
     **baixar relatório financeiro**. Se houver recusas, traga também o **Extrato de glosa**.
     Passo a passo em [docs/pesquisa/petlove.md](docs/pesquisa/petlove.md).
2. Em **Conferência em massa (PDF)**, solte os arquivos na caixa de cada sistema.
3. **Só na primeira vez de cada formato**, confirme qual coluna é o paciente, a data, o valor etc.
4. Olhe a coluna **Total do PDF**. "Confere" quer dizer que a soma lida bate com o total impresso.
   "Não confere" quer dizer que a leitura pode ter perdido linhas: não confie no resultado desse arquivo.
5. Clique em **Conferir tudo**.

Prefere um arquivo por vez? Use **Nova auditoria**, que mostra a pré-visualização e pede as colunas de cada arquivo.

Para apagar os dados locais, apague a pasta `data/` (com o programa fechado).

---

## Como a conferência funciona

1. **Normalização:** nomes sem acento, sem pontuação e em minúsculas; datas e valores convertidos.
2. **Bloqueio por data:** só são comparados registros dentro da tolerância de dias (padrão ±1). Na
   auditoria financeira, só registros da **mesma natureza de valor**.
3. **Pontuação de 0 a 100** por média ponderada. Pesos padrão: paciente 25, tutor 20, data 20,
   procedimento 15, veterinário 10, valor 10. Um campo ausente em um dos lados fica fora da conta.
4. **Níveis:**
   - **Forte** (≥ 85): exige também paciente ≥ 85 **e** tutor ≥ 80. O nome do paciente sozinho
     nunca garante correspondência forte.
   - **Provável** (≥ 70): exige que o tutor não seja muito diferente.
   - **Incerta** (≥ 50): vai para revisão humana.
   - **Trava de segurança:** se paciente **e** tutor forem muito diferentes, o par é descartado,
     mesmo com data, serviço e valor iguais.
5. **Atribuição 1:1:** os pares são aceitos do maior para o menor score, e cada registro entra em
   no máximo um par. Se sobrar uma alternativa quase tão boa sem par, o caso é marcado como
   **ambíguo** e vai para revisão.
6. **Classificação:** correspondente, ausente na Petlove, ausente no SimplesVet, valor divergente,
   status divergente (cancelado em um só sistema), possível duplicidade, glosado pela Petlove, provável
   particular, exige revisão humana e sem contraparte comparável (financeiro).
   - Um registro **cancelado** que falta no outro sistema aparece como informativo, sem exigir revisão.
   - Quando o par é incerto, a revisão humana vem antes de afirmar uma divergência de valor.

Todas as tolerâncias, limites, pesos e equivalências de procedimentos podem ser ajustados em
**Regras e equivalências**. Cada auditoria guarda uma cópia das regras usadas, para ser reproduzida depois.

---

## Segurança e LGPD

- Tudo roda no computador da clínica. O servidor escuta apenas em `localhost`.
- O sistema não solicita nem armazena credenciais do SimplesVet ou da Petlove. O banco não tem
  nenhum campo para isso, e há um teste que verifica.
- `.gitignore` bloqueia `data/`, bancos `*.db`, PDFs, planilhas e CSVs (exceto os `sample_data/FICTICIO_*`),
  `.env` e arquivos de credenciais.
- O Excel exportado contém dados pessoais: guarde-o em local protegido.
- **Recomendação:** use criptografia de disco no computador da clínica (BitLocker no Windows ou
  FileVault no macOS), porque o SQLite não é criptografado.

---

## Estrutura do projeto

```
app/                      Interface Streamlit (somente apresentação)
  main.py                 Ponto de entrada e menu lateral
  views/                  Dashboard, Conferência em massa, Nova auditoria, Conferência, Revisão, Histórico, Regras
  ui/                     Tema e componentes visuais
babydog_audit/            Núcleo em Python, independente da interface e testável
  domain/                 Campos canônicos e enumerações
  bulk/                   Conferência em massa: formatos, consolidação, períodos e totais
  importers/pdf/          Partes internas do leitor de PDF (entrada: importers/pdf_reader.py)
  importers/              Leitura de PDF/CSV/XLSX, perfis, mapeamento e validação
  normalization/          Nomes, datas, valores em reais, status, natureza
  engine/                 Regras, pontuação, conciliação 1:1, duplicidades, classificação
  storage/                SQLite (schema.sql + acesso)
  export/                 Excel
  integrations/           ESTRUTURAS para Playwright, n8n e notificações (não implementadas)
  demo.py                 Dados fictícios
sample_data/              Arquivos FICTICIO_* de demonstração
tests/                    pytest
docs/adr/                 Registro de decisões técnicas
docs/pesquisa/            O que se sabe sobre SimplesVet e Petlove, com fontes e passo a passo
```

## Testes

```bash
pytest
```

Padrão de código: `ruff format .` e `ruff check .` (configuração em `pyproject.toml`).
