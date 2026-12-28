# ADR 0002: conferência em massa a partir de PDF

- Data: 28/12/2026
- Situação: aceita
- Complementa: [ADR 0001](0001-arquitetura-do-mvp.md)

## Contexto

O dono da clínica quer conferir os lançamentos em lote usando os PDFs exportados do SimplesVet e da
Petlove, sem mapear um arquivo por vez. Ainda não há PDFs reais. A pesquisa em
[docs/pesquisa](../pesquisa) descreve o que é público sobre os dois sistemas; nenhum cabeçalho de
coluna foi visto.

## Decisões

1. **O PDF vira uma tabela comum (`RawTable`).** O motor, a normalização e a exportação não sabem que a
   origem é um PDF. Contrato em `babydog_audit/importers/pdf_types.py`.
2. **Uma confirmação por layout, não por arquivo.** As colunas são sugeridas, e a pessoa confirma na
   primeira vez que um layout aparece. Depois disso, PDFs iguais entram sozinhos. Mantém a regra de não
   presumir nomes de colunas sem obrigar trabalho repetido.
3. **Prova de leitura.** O total impresso no PDF é comparado com a soma do que foi extraído. Linhas que
   não viraram registro são mostradas, nunca descartadas em silêncio.
4. **PDF é o caminho principal, mas Excel e CSV também entram.** O único PDF da Petlove confirmado
   publicamente traz o total do mês; a lista por atendimento confirmada sai em Excel.
5. **Vendas particulares são separadas.** O SimplesVet lista todas as vendas. Uma venda sem par de um
   paciente que nunca aparece na Petlove é "provável particular", e não erro.
6. **Repasse e coparticipação são somados antes de apontar divergência**, quando o arquivo traz a coluna.
   Sem a coluna não há prova, e a diferença continua sendo apontada.
7. **Glosa tem tipo próprio.** O Extrato de glosa entra como mais um arquivo da Petlove.
8. **Código repetido não é duplicidade por si só.** Uma venda do SimplesVet reúne vários itens e pode
   reunir vários animais.
9. **Biblioteca: pdfplumber (licença MIT).** PyMuPDF foi descartado por ser AGPL.

## Alternativas descartadas

- **OCR para PDF digitalizado.** Os sistemas geram PDF com texto. OCR aumentaria o pacote e erraria
  valores sem avisar. PDF em imagem é recusado com explicação.
- **Layouts fixos no código para cada sistema.** Quebraria no primeiro PDF diferente do suposto.
- **IA ou serviço externo para ler o PDF.** Enviaria dados de clientes para fora do computador.

## Riscos aceitos

- Nenhum PDF real foi testado. O primeiro arquivo de cada sistema pode exigir ajuste no leitor.
- Sem coluna de coparticipação, atendimentos do plano podem aparecer como valor divergente.
- Venda excluída no SimplesVet e atendimento cancelado na Petlove somem dos relatórios e aparecem como
  ausência. O texto da ocorrência avisa disso, mas não há como distinguir pelo arquivo.
