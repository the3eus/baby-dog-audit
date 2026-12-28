# Pesquisa: SimplesVet

Pesquisa feita em 28/12/2026, só com fontes públicas. Nenhum arquivo real exportado do SimplesVet foi visto.

## Como ler este documento

- **CONFIRMADO**: a página indicada no link afirma isso.
- **INFERIDO**: conclusão nossa, com o motivo ao lado.

**Limite importante.** A rede desta sessão bloqueia o acesso direto a `simples.vet` e `ajuda.simples.vet`. A central de ajuda oficial é `suporte.simples.vet`, e o conteúdo dos artigos foi lido pelos resumos e trechos que a ferramenta de busca devolve, não abrindo as páginas nem vendo as imagens delas. Isso tem duas consequências:

1. Os artigos descrevem os campos em texto corrido. O **nome exato do cabeçalho no PDF não foi visto em nenhum caso**. Os termos abaixo servem para sugerir associações, nunca para associar sozinho.
2. Antes de fixar qualquer regra no código, vale abrir os links marcados como principais em "Fontes" e conferir com um PDF real.

## Resumo

1. **O melhor PDF para a conferência operacional é o relatório "Detalhado" de Vendas > Consulta Vendas.** Traz data e horário da venda, nome do tutor, e-mail, nome do animal, usuário que cadastrou, usuário comissionado, produto ou serviço, valor unitário, quantidade, desconto, valor líquido, total líquido e status. Se a venda está baixada, traz também a forma e a data de pagamento. CONFIRMADO: [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos)
2. **O código da venda aparece na tela (aba Lista de vendas), mas o artigo não o cita no PDF Detalhado.** O `id_externo` pode faltar no arquivo. CONFIRMADO quanto à tela: [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos)
3. **Existe um módulo oficial, "Controle do plano Petlove".** Ele separa cada procedimento em **coparticipação** (paga pelo tutor) e **repasse** (pago depois pela Petlove). É gratuito e só existe no plano Clínica e Hospital. CONFIRMADO: [Guia completo](https://suporte.simples.vet/pt-BR/articles/12983142-guia-completo-controle-do-plano-de-saude-petlove), [FAQ](https://suporte.simples.vet/pt-BR/articles/15252038-perguntas-frequentes-controle-do-plano-petlove)
4. **O valor de uma venda Petlove muda conforme a tela.** Na venda fica o valor pago pelo tutor. Já a Venda Bruta e a Venda Líquida da aba Resumo somam coparticipação e repasse. CONFIRMADO: [Lição 5](https://suporte.simples.vet/pt-BR/articles/15003362-licao-5-como-acompanhar-e-conciliar-os-repasses-da-petlove), [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos). Não sabemos qual dos dois o PDF Detalhado mostra por item.
5. **Venda excluída some.** Ela deixa de constar na tela de vendas e na ficha do cliente, e o repasse Petlove ligado a ela é apagado junto. Um cancelamento só no SimplesVet aparece na auditoria como "falta no SimplesVet", não como "cancelado". CONFIRMADO quanto ao sumiço: [excluir venda em aberto](https://suporte.simples.vet/pt-BR/articles/3719569-como-excluir-uma-venda-em-aberto), [editar ou excluir venda baixada](https://suporte.simples.vet/pt-BR/articles/1505305-como-editar-ou-excluir-uma-venda-baixada-hoje). O efeito na auditoria é INFERIDO.
6. **Os status de venda falam de pagamento, não de atendimento.** São Em atendimento, Em aberto, Baixa parcial e Baixado, mais Orçamento como tipo de registro. "Em aberto" é venda lançada e não paga. CONFIRMADO: [Lição 3, status](https://suporte.simples.vet/pt-BR/articles/2903294-licao-3-como-entender-o-status-das-vendas-no-simplesvet)
7. **"Conciliado" não prova que a Petlove pagou.** A marcação é manual, e "Conciliar em massa" muda todos os não conciliados do mês, inclusive os que deveriam ser glosados. CONFIRMADO: [Lição 5](https://suporte.simples.vet/pt-BR/articles/15003362-licao-5-como-acompanhar-e-conciliar-os-repasses-da-petlove)
8. **A SimplesVet pertence à Petlove desde julho de 2025.** CONFIRMADO: [SimplesVet e Petlove](https://simples.vet/simplesvet-e-petlove/)

## 1. Relatórios

### 1.1 Vendas > Consulta Vendas (principal)

Alguns artigos chamam o mesmo menu de "Vendas > Vendas". Tudo nesta seção é CONFIRMADO pela [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), salvo indicação.

- **Filtros:** código da venda, cliente (nome ou telefone do cliente ou do pet), período e status (pago, não pago, orçamento, em atendimento). Há um filtro avançado no funil amarelo. Fonte: [localizar venda ou orçamento](https://suporte.simples.vet/pt-BR/articles/5768267-como-localizar-uma-venda-ou-orcamento-atraves-do-menu-vendas)
- **Abas:** Resumo, Totais por produto/serviço e Lista de vendas.
- **Período padrão:** o dia corrente. É preciso mudar.

| Saída | Formato | Campos citados no artigo |
|---|---|---|
| **Detalhado** | PDF | data e horário da venda; nome do tutor, e-mail e nome do animal; usuário que cadastrou a venda; usuário comissionado; produto ou serviço; valor unitário; quantidade; desconto; valor líquido; total líquido; status; forma e data de pagamento quando baixada |
| **Resumo** | PDF | totais de venda bruta, descontos, venda líquida e valores em aberto (sem linhas por venda) |
| **Vendas por data** | PDF | quantidade de vendas por dia, ticket médio, total de descontos, acréscimos |
| **Totais por produto/serviço** | PDF ou Excel | itens por grupo, quantidade e valor bruto totais |
| **Custo x Venda bruta** | PDF ou Excel | quantidade vendida, custo de aquisição, valor de venda bruta |
| **Exportar para CSV** | CSV | data, hora e status da venda; data e hora da baixa; forma de pagamento; funcionário; cliente; endereço; contatos; informações do animal; itens; grupo; tipo (produto/serviço); valor unitário; quantidade; valor bruto; desconto; valor líquido; "etc." Não inclui comissões |

- **Aba Lista de vendas (tela):** código da venda, data e hora da venda, nome do cliente, nome do pet, valor da venda e status.
- **Só o Detalhado serve** entre os PDFs, porque os outros não têm linha por animal. INFERIDO a partir da tabela.

### 1.2 Atendimentos (Beta > Atendimentos)

CONFIRMADO: [relatórios de atendimentos realizados](https://suporte.simples.vet/pt-BR/articles/1515073-como-gerar-relatorios-de-atendimentos-realizados). Artigo com cerca de 818 dias, então o menu pode ter mudado.

- Lista os eventos registrados nas fichas: vacina, exame, atendimento, receita e outros.
- **Filtros:** hoje, ontem ou período. Para usar período é preciso escolher antes o **Evento**. Também filtra por cliente, espécie e usuário.
- **Formatos:** PDF ou Excel (CSV), pelo ícone de impressora.
- **Colunas:** o artigo não informa. Não há menção a valor.
- Só no plano Clínica e Hospital.
- Uso sugerido: complementar, para achar atendimento feito e não lançado como venda. INFERIDO.

### 1.3 Recebimentos (Vendas > Recebimentos)

CONFIRMADO: [Lição 10](https://suporte.simples.vet/pt-BR/articles/2973059-licao-10-como-acompanhar-os-seus-recebimentos-atraves-do-simplesvet), [Lista de Recebimentos](https://suporte.simples.vet/pt-BR/articles/8233172-como-acompanhar-a-lista-de-recebimentos-de-vendas)

- Mostra só vendas baixadas, organizadas pela **data da baixa**, não pela data da venda.
- **Relatórios:** Detalhado e Resumido, pelo ícone de impressora, além de "Exportar para Excel".
- **Colunas citadas da Lista de Recebimentos:** código da venda, data da venda, data e hora da baixa, forma de recebimento, valor da venda. A lista do artigo pode não ser completa.
- Em baixa parcial, mostra só o valor já pago.
- Com o módulo Petlove ativo, há um indicador de repasse, contado quando a conciliação é feita.

### 1.4 Gestão Petlove > Conciliação de repasses

CONFIRMADO: [Lição 5](https://suporte.simples.vet/pt-BR/articles/15003362-licao-5-como-acompanhar-e-conciliar-os-repasses-da-petlove)

- **Filtros:** Não conciliados, Conciliados, Glosados.
- **Ações:** Marcar como conciliado, Marcar como não conciliado, Glosar procedimento (com motivo escolhido numa lista da Petlove), Conciliar em massa por mês.
- Exige permissão para o menu Gestão Petlove.
- **Colunas e exportação:** não documentadas. É a tela de conteúdo mais próximo do que a auditoria financeira precisa, mas não sabemos se gera PDF.

### 1.5 Financeiro > Lançamentos

CONFIRMADO: [Lição 6, contas a receber](https://suporte.simples.vet/pt-BR/articles/2977860-licao-6-como-utilizar-filtros-para-visualizar-contas-a-receber), [Lição 4, contas a pagar](https://suporte.simples.vet/pt-BR/articles/5353762-licao-4-como-realizar-a-gestao-de-contas-a-pagar)

- **Filtros:** período e filtro avançado (ícone laranja): categoria, descrição, valor, forma de pagamento, situação, natureza da conta. O padrão é regime de caixa, com opção de competência.
- **Formatos:** PDF ou Excel, pelo ícone de impressora no canto superior direito.
- **Colunas:** não documentadas.
- Uma venda Petlove gera dois lançamentos: o valor pago pelo cliente (que pode misturar coparticipação e itens particulares) e o repasse. O repasse fica na categoria **"Repasse Petlove em aberto"** (não conciliados e glosados) e passa para **"Repasse Petlove"** quando conciliado. Fonte: [Lição 4 Petlove](https://suporte.simples.vet/pt-BR/articles/15002221-licao-4-como-lancar-procedimentos-petlove-em-uma-venda)

### 1.6 Comissões

CONFIRMADO: [minhas comissões](https://suporte.simples.vet/pt-BR/articles/2904998-como-consultar-as-minhas-comissoes), [comissões a pagar](https://suporte.simples.vet/pt-BR/articles/2741974-licao-3-como-conferir-as-comissoes-a-pagar), [extratos e recibos](https://suporte.simples.vet/pt-BR/articles/2742015-licao-6-como-gerenciar-extratos-e-recibos)

- **Comissionamento > Minhas comissões** mostra: Venda, Código da venda, Item vendido, Cliente, data da Baixa, valor Base, Percentual e valor da Comissão. O animal não é citado.
- **Comissionamento > Comissões em aberto:** abre por funcionário e imprime pelo ícone na parte inferior da tela.
- **Comissionamento > Extratos:** imprime Recibo ou Extrato.
- Coparticipação e repasse geram comissões em lançamentos separados. Fonte: [comissões Petlove](https://suporte.simples.vet/pt-BR/articles/15003636-como-comissionar-funcionarios-em-vendas-com-procedimentos-petlove)

### 1.7 Outros

| Relatório | Onde | Formato | Observação | Fonte |
|---|---|---|---|---|
| Movimento de Caixa | Vendas > Movimentos de Caixa | PDF | Movimentações com data, hora, tipo, descrição, conta, usuário, forma de recebimento e valor | [Lição 12](https://suporte.simples.vet/pt-BR/articles/8232852-licao-12-como-acompanhar-o-movimento-de-caixa-no-simplesvet) |
| Minhas Vendas | Botão Relatórios | não informado | Visão do próprio funcionário | [Guia](https://suporte.simples.vet/pt-BR/articles/6644717-guia-completo-minhas-vendas) |
| Agenda | Agenda > Agenda | impressão | Resumido ou completo | [Agenda v2](https://suporte.simples.vet/pt-BR/articles/595008-como-imprimir-os-agendamentos-v2) |
| Saldo dos clientes | Vendas > Saldo dos clientes | impressão, Excel, Google Planilhas | Contas a receber por cliente | [Saldo](https://suporte.simples.vet/pt-BR/articles/6653110-o-que-e-o-saldo-dos-clientes) |
| Inteligência de vendas | Inteligência > Vendas | CSV | Vendas, clientes e animais | [Inteligência](https://suporte.simples.vet/pt-BR/articles/5536397-como-conhecer-mais-funcoes-de-inteligencia-de-vendas) |
| Histórico do animal | ficha do animal | PDF | Um animal por vez; não serve para lote | [Histórico](https://suporte.simples.vet/pt-BR/articles/1444217-como-imprimir-o-historico-do-animal) |
| Internação | Internação > Relatórios | PDF ou CSV | Por período | [Internação](https://suporte.simples.vet/pt-BR/articles/76397-como-emitir-relatorios-de-internacao) |
| Log | Consultas > Log | tela | Quem criou, alterou ou apagou cada registro; abre no dia atual | [Log](https://suporte.simples.vet/pt-BR/articles/3702984-o-que-e-e-para-que-serve-o-log) |

## 2. Como o PDF sai e quais os limites

- O padrão do sistema é o **ícone de impressora** da própria tela, que oferece PDF e, em várias telas, Excel ou CSV. CONFIRMADO: [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), [atendimentos](https://suporte.simples.vet/pt-BR/articles/1515073-como-gerar-relatorios-de-atendimentos-realizados), [lançamentos](https://suporte.simples.vet/pt-BR/articles/2977860-licao-6-como-utilizar-filtros-para-visualizar-contas-a-receber)
- **Limite de período ou de linhas:** nenhum foi encontrado. Isso não prova que não exista.
- **Permissões:** quase toda tela depende do perfil de acesso do usuário. CONFIRMADO nos mesmos artigos.
- **PDF com texto selecionável:** INFERIDO, por ser gerado pelo sistema e não digitalizado. Só um arquivo real confirma.
- **Imprimir a tela pelo navegador** (Ctrl+P, salvar como PDF) seria a saída para a Conciliação de repasses. INFERIDO: nenhum artigo descreve isso, e telas com rolagem ou paginação podem sair cortadas.

## 3. Como atendimentos e vendas são registrados

**Atendimento e venda são coisas diferentes.** O atendimento é um evento na ficha do animal, com tipo, resumo e texto. A venda é o registro comercial e pode nascer no Ponto de Venda (PDV), na aba Venda da ficha ou na agenda. CONFIRMADO: [registrar atendimento](https://suporte.simples.vet/pt-BR/articles/750601-como-registrar-um-atendimento-clinico), [Lição 4 Petlove](https://suporte.simples.vet/pt-BR/articles/15002221-licao-4-como-lancar-procedimentos-petlove-em-uma-venda). Portanto pode haver atendimento sem venda (INFERIDO).

### Status da venda

| Status | Significado | Fonte |
|---|---|---|
| Em atendimento | Lançada com o serviço em andamento (antiga "pré-venda"). À meia-noite vira "Em aberto" sozinha | [Venda em atendimento](https://suporte.simples.vet/pt-BR/articles/111374-o-que-e-a-venda-em-atendimento-antiga-pre-venda) |
| Em aberto | Lançada, sem pagamento informado | [Status](https://suporte.simples.vet/pt-BR/articles/2903294-licao-3-como-entender-o-status-das-vendas-no-simplesvet) |
| Baixa parcial | Parte paga; o resto fica como saldo do cliente | [Status](https://suporte.simples.vet/pt-BR/articles/2903294-licao-3-como-entender-o-status-das-vendas-no-simplesvet) |
| Baixado / Baixada | Pagamento total registrado | [Status](https://suporte.simples.vet/pt-BR/articles/2903294-licao-3-como-entender-o-status-das-vendas-no-simplesvet) |
| Orçamento | Proposta; não gera débito, estoque nem comissão. Vira venda por "Transformar em Venda" | [Orçamento no PDV](https://suporte.simples.vet/pt-BR/articles/111364-como-fazer-um-orcamento-pelo-ponto-de-venda), [converter](https://suporte.simples.vet/pt-BR/articles/3684432-como-converter-um-orcamento-em-venda-no-simplesvet) |

O texto exato impresso na coluna de status do PDF não foi visto. A documentação alterna "Baixado", "Baixada" e "Pago".

### Cancelamento, estorno e devolução

- **Não encontramos status "cancelada" nem operação chamada "estorno".** O que existe é remover a baixa, excluir ou devolver.
- **Remover a baixa:** a venda volta a "Em aberto" e o lançamento financeiro é excluído. CONFIRMADO: [remover ou editar baixa](https://suporte.simples.vet/pt-BR/articles/11538549-como-remover-ou-editar-baixa-de-uma-ou-multiplas-vendas)
- **Excluir:** só com a venda em aberto (e o repasse também). Some da tela de vendas e da ficha. CONFIRMADO: [excluir venda em aberto](https://suporte.simples.vet/pt-BR/articles/3719569-como-excluir-uma-venda-em-aberto), [FAQ Petlove](https://suporte.simples.vet/pt-BR/articles/15252038-perguntas-frequentes-controle-do-plano-petlove)
- **Rastro da exclusão:** Consultas > Log mostra quem apagou o registro. CONFIRMADO: [Log](https://suporte.simples.vet/pt-BR/articles/3702984-o-que-e-e-para-que-serve-o-log)
- **Devolução:** vira crédito ou restituição. As devoluções são listadas em Financeiro > Lançamentos, categoria "Devoluções". CONFIRMADO: [guia de devolução](https://suporte.simples.vet/pt-BR/articles/6428612-guia-completo-devolucao-de-vendas) e artigos ligados a ele; a busca não separou qual deles traz o trecho.

### Armadilhas para a conciliação

- **Venda com vários animais.** Por padrão, vendas do mesmo cliente no mesmo dia são unificadas. Um mesmo código pode ter mais de um animal, então código da venda repetido **não** significa duplicidade. A unificação é CONFIRMADA: [vendas unificadas](https://suporte.simples.vet/pt-BR/articles/5604719-como-realizar-vendas-unificadas-por-cliente). O cuidado é INFERIDO.
- **Pacotes.** O item conta quando o pacote é vendido; o consumo posterior não entra nos totais. CONFIRMADO: [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos)
- **Datas.** Consulta Vendas usa a data em que a venda foi registrada; Recebimentos e Caixa usam a data da baixa. CONFIRMADO: [Vendas x Financeiro](https://suporte.simples.vet/pt-BR/articles/8206048-quais-as-diferencas-e-finalidades-dos-menus-de-vendas-e-financeiro)

## 4. Atendimento pelo plano e integração com a Petlove

### Com o módulo "Controle do plano Petlove"

- **Requisitos:** plano Clínica e Hospital, cadastro no Portal da Petlove, ativação no Mapa do Sucesso por gestor ou administrador. CONFIRMADO: [Lição 1](https://suporte.simples.vet/pt-BR/articles/12976780-licao-1-como-realizar-a-configuracao-inicial-do-controle-do-plano-petlove)
- **Procedimentos:** cadastrados em Produtos e Serviços com Tipo "Procedimento Petlove" e vinculados a um "Serviço Petlove", ou importados na configuração. CONFIRMADO: [Lição 3](https://suporte.simples.vet/pt-BR/articles/15001014-licao-3-como-cadastrar-os-procedimentos-petlove-da-sua-empresa)
- **Valores:** coparticipação e repasse são preenchidos automaticamente na venda. CONFIRMADO: [Guia completo](https://suporte.simples.vet/pt-BR/articles/12983142-guia-completo-controle-do-plano-de-saude-petlove). Podem ser editados: a coparticipação por quem tem permissão de alterar preço, o repasse antes da conciliação. CONFIRMADO: [FAQ](https://suporte.simples.vet/pt-BR/articles/15252038-perguntas-frequentes-controle-do-plano-petlove)
- **Animal:** campo "Possui plano de saúde Petlove" = Sim, com microchip obrigatório. CONFIRMADO: [Lição 2](https://suporte.simples.vet/pt-BR/articles/12982622-licao-2-como-cadastrar-tutores-e-animais-com-plano-petlove)
- **Regras:** o procedimento precisa estar autorizado e o plano ativo; não se aplica desconto total. CONFIRMADO: [Lição 4](https://suporte.simples.vet/pt-BR/articles/15002221-licao-4-como-lancar-procedimentos-petlove-em-uma-venda)
- **Número de guia:** nenhum artigo cita um campo para isso. Sem ele, a ligação entre os sistemas depende de animal, tutor, data e procedimento (INFERIDO).

### O módulo elimina o lançamento duplo?

Não há confirmação disso. Os artigos dizem que algumas ações continuam no Portal da Petlove. No caso de compra avulsa (carência ou limite atingido), a orientação é lançar **primeiro no SimplesVet e depois no portal**. CONFIRMADO: [Guia completo](https://suporte.simples.vet/pt-BR/articles/12983142-guia-completo-controle-do-plano-de-saude-petlove), [FAQ](https://suporte.simples.vet/pt-BR/articles/15252038-perguntas-frequentes-controle-do-plano-petlove). Um texto do blog citava a emissão de guias dentro do SimplesVet como novidade futura: [blog](https://simples.vet/blog/gestao/plano-de-saude-pet/). INFERIDO: o lançamento duplo continua, e com ele o risco de esquecer um dos lados.

### Sem o módulo

Não há orientação oficial de como lançar plano (forma de recebimento, tabela de preço ou serviço à parte). Cada clínica pode ter seu jeito, então **é preciso perguntar ao dono**. Também não encontramos módulo genérico para outros convênios.

## 5. Nomes usados pelo produto

| Conceito | Termos encontrados | Fonte |
|---|---|---|
| Animal | animal, pet | [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) |
| Tutor | cliente (mais comum nas telas de venda), tutor, responsável | [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), [compras do cliente](https://suporte.simples.vet/pt-BR/articles/111383-como-vejo-tudo-que-um-cliente-comprou-em-um-determinado-periodo) |
| Veterinário | funcionário, usuário comissionado, usuário | [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), [atendimentos](https://suporte.simples.vet/pt-BR/articles/1515073-como-gerar-relatorios-de-atendimentos-realizados) |
| Serviço | produto ou serviço, item, Procedimento Petlove | [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), [Lição 3](https://suporte.simples.vet/pt-BR/articles/15001014-licao-3-como-cadastrar-os-procedimentos-petlove-da-sua-empresa) |
| Valor | valor unitário, valor bruto, desconto, valor líquido, total líquido, coparticipação, repasse | [Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), [Lição 4](https://suporte.simples.vet/pt-BR/articles/15002221-licao-4-como-lancar-procedimentos-petlove-em-uma-venda) |

Nenhum relatório encontrado tem um campo chamado "veterinário".

## 6. API e exportação de dados (para depois)

- **API pública:** nenhuma documentação oficial encontrada. Um cliente afirmou no Reclame Aqui, há cerca de 920 dias, que o sistema não tem API, e a resposta da empresa não tratou disso. É relato de uma pessoa: [Reclame Aqui](https://www.reclameaqui.com.br/simples-vet/continuo-sem-respostas-e-sem-solucao_uoAaLJ2Ei9XUE3GI/)
- **CSV de Consulta Vendas:** se o dono aceitar algo além de PDF, é a melhor fonte, porque já vem em colunas e separa data da venda e data da baixa. A existência é CONFIRMADA ([Lição 9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos)); a recomendação é nossa.
- **Backup completo:** pedido ao suporte por chat ou e-mail, em CSV, enviado em até 24 horas a administrador ou gestor, com download por até 7 dias. CONFIRMADO: [backup](https://suporte.simples.vet/pt-BR/articles/8228733-quando-e-como-pedir-o-backup-de-dados-do-simplesvet)

## Passo a passo: como tirar os PDFs

### PDF 1: vendas do período (o mais importante)

1. Abra **Vendas > Consulta Vendas**. Se não aparecer, procure **Vendas > Vendas** ou peça permissão ao administrador do sistema.
2. Troque o período. A tela abre só com o dia de hoje.
3. Deixe o filtro de status sem restrição e clique na **lupa**.
4. Clique no **ícone de impressora**, no canto superior direito.
5. Escolha **Detalhado**. O "Resumo" não serve, porque só traz totais.
6. Salve o arquivo.

Confira na sua tela:
- O PDF mostra o nome do animal em cada linha?
- Aparece o código da venda?
- Numa venda com procedimento Petlove, o valor é só o que o tutor pagou ou inclui o repasse?

Comece com uma semana. Não encontramos limite de período documentado, mas um arquivo pequeno é mais fácil de conferir.

### PDF 2: financeiro

1. Abra **Financeiro > Lançamentos** e escolha o período.
2. Clique no **ícone laranja** para abrir o filtro avançado. Ele vem em **Regime de Caixa**; o Regime de Competência também está disponível.
3. Se você usa o módulo Petlove, filtre pelas categorias **Repasse Petlove** e **Repasse Petlove em aberto**.
4. Clique no **ícone de impressora**, no canto superior direito, e escolha **PDF**.

Confira na sua tela: aparecem o nome do animal, o do tutor ou o código da venda? Sem nenhum deles, este PDF só permite comparar totais.

### Também vale olhar: Conciliação de repasses

Abra **Gestão Petlove > Conciliação de repasses** e veja se existe botão de imprimir ou exportar. A ajuda oficial não menciona nenhum. Se o menu não aparecer, pode ser falta de permissão ou módulo desativado.

### PDF 3 (opcional): atendimentos

1. Abra **Beta > Atendimentos**. O menu pode ter mudado de lugar.
2. Escolha primeiro o **Evento** e depois o período.
3. Clique no **ícone de impressora** e escolha **PDF**.

## Vocabulário para o importador

CONFIRMADO aqui significa que o artigo cita o campo. **O cabeçalho exato do PDF não foi visto**, então use os termos só como sugestão, sempre com revisão do usuário.

Links usados na tabela: [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) = Consulta Vendas; [LR](https://suporte.simples.vet/pt-BR/articles/8233172-como-acompanhar-a-lista-de-recebimentos-de-vendas) = Lista de Recebimentos; [COM](https://suporte.simples.vet/pt-BR/articles/2904998-como-consultar-as-minhas-comissoes) = Minhas comissões; [P4](https://suporte.simples.vet/pt-BR/articles/15002221-licao-4-como-lancar-procedimentos-petlove-em-uma-venda) e [P5](https://suporte.simples.vet/pt-BR/articles/15003362-licao-5-como-acompanhar-e-conciliar-os-repasses-da-petlove) = lições Petlove 4 e 5; [ST](https://suporte.simples.vet/pt-BR/articles/2903294-licao-3-como-entender-o-status-das-vendas-no-simplesvet) = status.

| Campo nosso | Termo no SimplesVet | Situação | URL |
|---|---|---|---|
| paciente | nome do animal (PDF Detalhado); nome do pet (Lista de vendas) | CONFIRMADO | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) |
| tutor | nome do tutor (PDF Detalhado); cliente (Lista de vendas, CSV) | CONFIRMADO | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) |
| tutor | responsável | CONFIRMADO como termo de tela, não de relatório | [compras do cliente](https://suporte.simples.vet/pt-BR/articles/111383-como-vejo-tudo-que-um-cliente-comprou-em-um-determinado-periodo) |
| data | data e hora (ou horário) da venda | CONFIRMADO | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) |
| data (não usar na operacional) | data da baixa; data de pagamento | CONFIRMADO que o campo existe; "não usar" é INFERIDO, porque é a data do pagamento | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), [LR](https://suporte.simples.vet/pt-BR/articles/8233172-como-acompanhar-a-lista-de-recebimentos-de-vendas) |
| veterinario | usuário comissionado (PDF Detalhado); funcionário (CSV) | Campo CONFIRMADO; ser o veterinário é INFERIDO, pois pode ser outro funcionário | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) |
| veterinario (não usar) | usuário que cadastrou a venda | Campo CONFIRMADO; "não usar" é INFERIDO, pois tende a ser a recepção | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) |
| procedimento | produto ou serviço (PDF Detalhado); itens (CSV); item (comissões) | CONFIRMADO | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), [COM](https://suporte.simples.vet/pt-BR/articles/2904998-como-consultar-as-minhas-comissoes) |
| valor | valor líquido (do item) | Campo CONFIRMADO; ser o melhor para comparar é INFERIDO, por já descontar o desconto | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) |
| valor (alternativas) | valor unitário, valor bruto, total líquido, valor da venda | CONFIRMADO. "Total líquido" e "valor da venda" parecem ser da venda inteira (INFERIDO pelo nome) | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) |
| status | Baixado, Baixa parcial, Em aberto, Em atendimento | CONFIRMADO | [ST](https://suporte.simples.vet/pt-BR/articles/2903294-licao-3-como-entender-o-status-das-vendas-no-simplesvet) |
| status | Orçamento (separar: não é venda) | CONFIRMADO | [orçamento](https://suporte.simples.vet/pt-BR/articles/111364-como-fazer-um-orcamento-pelo-ponto-de-venda) |
| status (repasse) | Não conciliado, Conciliado, Glosado | CONFIRMADO | [P5](https://suporte.simples.vet/pt-BR/articles/15003362-licao-5-como-acompanhar-e-conciliar-os-repasses-da-petlove) |
| natureza_valor | coparticipação (pago pelo tutor); repasse (a receber da Petlove) | CONFIRMADO como conceito; ser coluna de relatório não foi confirmado | [P4](https://suporte.simples.vet/pt-BR/articles/15002221-licao-4-como-lancar-procedimentos-petlove-em-uma-venda) |
| natureza_valor | Repasse Petlove; Repasse Petlove em aberto (categorias do financeiro) | CONFIRMADO | [P4](https://suporte.simples.vet/pt-BR/articles/15002221-licao-4-como-lancar-procedimentos-petlove-em-uma-venda) |
| id_externo | código da venda (Lista de vendas, Lista de Recebimentos, comissões) | CONFIRMADO nas telas; não citado no PDF Detalhado | [L9](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos), [LR](https://suporte.simples.vet/pt-BR/articles/8233172-como-acompanhar-a-lista-de-recebimentos-de-vendas) |

### Como o código atual lê esses termos

Testado em 28/12/2026 com `normalize_status` e `normalize_natureza` (`babydog_audit/normalization/status.py`). Nada foi alterado.

| Termo | Resultado hoje | Observação |
|---|---|---|
| Baixado, Baixada, Baixa parcial, Em atendimento, Orçamento | DESCONHECIDO | São os status centrais do SimplesVet |
| Em aberto | PENDENTE | No SimplesVet é venda lançada e não paga; o serviço pode já ter sido feito |
| Não pago | REALIZADO | Acerta por acaso: a palavra contém "pago" |
| Conciliado, Não conciliado, Glosado | DESCONHECIDO | Status do repasse |
| Coparticipação | OUTRO | Sem natureza própria |
| Repasse Petlove em aberto | RECEBIMENTO | Ainda não foi recebido e pode estar glosado |
| Valor líquido, Total líquido | RECEBIMENTO | Em Consulta Vendas é o valor vendido menos o desconto, não dinheiro recebido |

## O que não foi possível confirmar

1. Cabeçalhos exatos, ordem das colunas e layout de qualquer PDF (tabela única ou agrupado por venda).
2. Se o PDF Detalhado traz o código da venda.
3. Se o PDF Detalhado mostra, por item Petlove, a coparticipação, o repasse ou a soma.
4. Colunas e exportação da tela Conciliação de repasses.
5. Colunas dos PDFs de Lançamentos, de Atendimentos e do Detalhado de Recebimentos.
6. Se os lançamentos de repasse citam animal, tutor ou código da venda.
7. Limite de período ou de linhas.
8. Se o módulo envia o procedimento à Petlove ou só o registra no SimplesVet.
9. Como lançar atendimento de plano sem o módulo.
10. Se existe relatório de vendas excluídas além do Log, e se o Log pode ser exportado.
11. Termos "comanda" e "ficha" como tipo de venda: não apareceram. "Ficha" aparece como ficha do animal.
12. API pública.

**Perguntas para o dono:** qual é o plano contratado do SimplesVet? O módulo Controle do plano Petlove está ativo, e desde quando? Sem ele, como a clínica lança o atendimento do plano?

## Fontes

Principais, para abrir e conferir primeiro:
- [Lição 9: Consulta Vendas](https://suporte.simples.vet/pt-BR/articles/2972996-licao-9-como-consultar-quantidade-de-produtos-e-servicos-vendidos) (cerca de 164 dias)
- [Guia completo: Controle do plano Petlove](https://suporte.simples.vet/pt-BR/articles/12983142-guia-completo-controle-do-plano-de-saude-petlove)
- [Lição 4: lançar procedimentos Petlove](https://suporte.simples.vet/pt-BR/articles/15002221-licao-4-como-lancar-procedimentos-petlove-em-uma-venda)
- [Lição 5: conciliar repasses](https://suporte.simples.vet/pt-BR/articles/15003362-licao-5-como-acompanhar-e-conciliar-os-repasses-da-petlove)
- [Perguntas frequentes: plano Petlove](https://suporte.simples.vet/pt-BR/articles/15252038-perguntas-frequentes-controle-do-plano-petlove)
- [Lição 3: status das vendas](https://suporte.simples.vet/pt-BR/articles/2903294-licao-3-como-entender-o-status-das-vendas-no-simplesvet)

Demais páginas oficiais estão ligadas ao lado de cada fato. As mais antigas, com maior chance de menu desatualizado: [atendimentos realizados](https://suporte.simples.vet/pt-BR/articles/1515073-como-gerar-relatorios-de-atendimentos-realizados) (cerca de 818 dias), [Lista de Recebimentos](https://suporte.simples.vet/pt-BR/articles/8233172-como-acompanhar-a-lista-de-recebimentos-de-vendas) (cerca de 800 dias) e [Vendas x Financeiro](https://suporte.simples.vet/pt-BR/articles/8206048-quais-as-diferencas-e-finalidades-dos-menus-de-vendas-e-financeiro) (cerca de 620 dias).

Fora da SimplesVet: [Reclame Aqui](https://www.reclameaqui.com.br/simples-vet/continuo-sem-respostas-e-sem-solucao_uoAaLJ2Ei9XUE3GI/) (relato de um cliente). Não encontramos vídeos ou avaliações que descrevessem colunas de relatórios.
