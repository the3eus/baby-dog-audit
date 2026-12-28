# Petlove Saúde: o lado do credenciado

Pesquisa feita em 28/12/2026, só com informação pública, sem login em nenhum sistema.

**Como ler as marcações**

- **CONFIRMADO**: o texto da página indicada diz isso. O link vem junto.
- **INFERIDO**: conclusão nossa, com o motivo ao lado.

**Limite importante desta pesquisa.** A rede deste ambiente bloqueia os sites da Petlove, então **nenhuma página foi aberta por inteiro**. O que está como CONFIRMADO veio dos trechos e resumos que a ferramenta de busca devolveu para cada página. Vários artigos da central de ajuda têm de 2 a 3 anos. Confira na tela antes de transformar em regra fixa.

## Resumo

1. **O portal tem dois nomes e um endereço só.** "Central de Saúde" e "Central Petlove" são o mesmo sistema: `central-de-saude.petlove.com.br`. CONFIRMADO ([F1][F1], [F15][F15])
2. **O único PDF confirmado mostra o valor total, e a lista por atendimento confirmada sai em Excel.** No Relatório Financeiro, o campo "relatório" traz um PDF com o valor total dos atendimentos aprovados. A opção "baixar relatório financeiro" gera um Excel com os atendimentos do período. CONFIRMADO ([F4][F4]). Não sabemos se o PDF também lista item por item. **Isso pode inviabilizar o plano de usar só PDF no lado da Petlove.**
3. **Atendimento cancelado some.** Ele deixa de aparecer no histórico e no relatório financeiro, e fica visível só internamente para a Petlove. CONFIRMADO ([F5][F5]). Um cancelamento na Petlove chega à ferramenta como *ausência*, e não como status "cancelado".
4. **Glosado também não aparece no Relatório Financeiro.** Fica em outra tela, "Extrato de glosa". CONFIRMADO ([F6][F6])
5. **Exame sem laudo não entra no histórico** até o resultado ser anexado. CONFIRMADO ([F13][F13])
6. **O valor se divide em coparticipação e repasse.** Em consultas, vacinas e na maioria dos procedimentos, o tutor paga a coparticipação na clínica. Em exames e anestesias, quem cobra é a Petlove. CONFIRMADO ([F16][F16])
7. **O ciclo é mensal.** O pagamento sai até o dia 30 do mês seguinte ao envio da nota fiscal. CONFIRMADO ([F7][F7])
8. **Nenhuma página pública lista os cabeçalhos das colunas** do histórico, do relatório financeiro ou do extrato de glosa. Só existem nomes de filtros, botões e campos.

## 1. Portal do credenciado

**Nome e acesso**

- Endereço: `https://central-de-saude.petlove.com.br/`. CONFIRMADO ([F1][F1], [F15][F15])
- A central de ajuda para tutores e credenciados escreve "Central de Saúde" ([F12][F12]). A central exclusiva de parceiros e a página do Repasse Já escrevem "Central Petlove" ([F2][F2], [F1][F1]). CONFIRMADO
- Perfis de usuário: Administrador (todas as telas), Financeiro (relatório financeiro, extrato de glosa e "Meus veterinários", sem lançar atendimentos) e Veterinário e/ou Recepção (sem acesso a essas telas). CONFIRMADO ([F3][F3])

**Telas citadas nas páginas públicas**

| Tela ou menu | O que mostra | Campos, filtros e botões citados | Exportação | Fonte |
|---|---|---|---|---|
| Novo Atendimento | Busca do pet e lançamento de procedimentos | "Pesquisar por", "Localizar Pet", "Pesquisar", "pesquise um procedimento", botão "REALIZAR" | Não citada | CONFIRMADO [F17][F17], [F11][F11] |
| Histórico de Atendimentos | Atendimentos lançados | Filtros: cliente, número do chip, veterinário, nome do pet ou período. Botões: "Buscar", "Ver", "Cancelar" | O manual tem um artigo sobre gerar Excel por período e outro sobre reimprimir o relatório de atendimento. Só os títulos foram vistos | CONFIRMADO [F13][F13], [F2][F2] |
| Relatório Financeiro | Só procedimentos aprovados para pagamento | "Ano", "Mês", "Buscar", "relatório", "baixar relatório financeiro", "Anexar Nota Fiscal", "Enviar Nota Fiscal", "Motivo de recusa", "Observação" | **PDF** com o valor total e **Excel** com os atendimentos do período | CONFIRMADO [F4][F4], [F6][F6], [F12][F12], [F8][F8] |
| Extrato de glosa | Procedimentos glosados | "recursar", "Ação necessária", "Observação" | Não encontrada | CONFIRMADO [F9][F9], [F6][F6] |
| Relatório de serviços | Exames aprovados depois da auditoria médica | Houve um aviso de "novos filtros", sem detalhe | Não encontrada | CONFIRMADO [F6][F6], [F2][F2] |
| Agendamento | Agendamentos e pedido de multa por falta | "Novo Agendamento", "Buscar", "SALVAR", "histórico", status "Finalizado" | Não citada | CONFIRMADO [F11][F11] |
| Atendimento Fisioterapia e Atendimento Acupuntura | Sessões compradas pelo tutor | Busca por CPF do cliente | Não citada | CONFIRMADO [F19][F19] |

Observações:

- O Excel de "baixar relatório financeiro" traz "todos os atendimentos lançados no período selecionado", e a tela traz só os aprovados. CONFIRMADO ([F4][F4], [F6][F6]). Não está claro se os glosados aparecem no Excel.
- "Relatório de serviços" e "Relatório Financeiro" podem ser a mesma tela com nomes diferentes. INFERIDO: os artigos usam os dois termos para o que foi aprovado e liberado conforme o calendário.
- Imprimir o Histórico pelo navegador e salvar em PDF pode ser uma saída para obter a lista por atendimento. INFERIDO: é um recurso do navegador. Não foi testado nesse portal, e a lista pode vir paginada.

## 2. A vida de um atendimento

1. **Identificar o pet.** Cliente Petlove ou Nofaro: número do microchip ou CPF. Cliente Porto.Pet migrado: CPF ou carteirinha. CONFIRMADO ([F17][F17])
2. **Ver a cobertura.** O botão "REALIZAR" ao lado do serviço indica que o plano cobre e que a clínica está credenciada para ele. CONFIRMADO ([F11][F11])
3. **Autorização.** Para planos Porto.Pet e Nofaro migrados, a Petlove diz que a liberação passou a ser automática. CONFIRMADO ([F18][F18]). Existe uma "análise prévia", pedida pelo tutor, com número de protocolo e prazo de até 10 dias úteis. CONFIRMADO ([F20][F20])
4. **Lançar o procedimento.** O prazo depende do tipo:
   - Microchipagem: no mesmo dia, sem lançamento retroativo. CONFIRMADO ([F4][F4])
   - Radiologia: antes da execução, sem retroativo. CONFIRMADO ([F21][F21])
   - Piometra: no dia e antes da execução. CONFIRMADO ([F22][F22])
   - Lançamento feito pela recepção com dados faltando: completar em até 24 horas, com risco de glosa. CONFIRMADO para internações e vacinas ([F23][F23], [F24][F24])
5. **Auditoria.** Acontece antes do pagamento. Confere cobertura, compatibilidade com o quadro clínico, erros operacionais e **repetição de procedimentos**. CONFIRMADO ([F10][F10])
6. **Resultado.** Aprovado vai para o Relatório Financeiro. Glosado vai para o Extrato de glosa. CONFIRMADO ([F6][F6])

**Cancelamento** ([F5][F5], [F14][F14])

- Caminho: Histórico de Atendimentos > "Ver" > "Cancelar" > motivo > "Sim". Um procedimento por vez. CONFIRMADO
- O próprio artigo cita "lançamentos duplicados" como motivo para cancelar. CONFIRMADO
- Se já foi pago, só pela central (11) 4800-3989, e o valor é descontado no relatório de pagamento seguinte. CONFIRMADO
- Se está glosado, não dá para cancelar direto. É preciso recursar informando que não foi realizado. CONFIRMADO
- Prazo para cancelar: não encontrado.

**O que não apareceu nas páginas para credenciados:** número de guia, senha de autorização, token do tutor e código de procedimento. Os textos falam em "atendimento", "procedimento" e "lançamento". O único token encontrado é o da integração com o Vetsmart, que é por clínica ([F25][F25]).

**Status.** Os textos usam "aprovado", "autorizado", "glosado" e "cancelado", mas nenhuma página lista os valores de uma coluna de status. "Finalizado" existe no Agendamento e **não significa que o atendimento aconteceu**: a falta do cliente também é registrada finalizando o agendamento como não realizado. CONFIRMADO ([F11][F11])

## 3. O dinheiro

**Ciclo e nota fiscal**

- O calendário passou de quinzenal para mensal. O recurso de glosa também é uma vez por mês. O prazo médio de pagamento foi de 22 para 40 dias. CONFIRMADO ([F8][F8])
- O pagamento sai até o dia 30 do mês seguinte ao envio do documento fiscal. Há calendários 2026 separados para pessoa física e jurídica, em PDF. CONFIRMADO ([F7][F7]). As datas dentro dos PDFs não foram vistas.
- Uma nota fiscal por competência, anexada no Relatório Financeiro. CONFIRMADO ([F12][F12])
- Nota recusada: o motivo fica no botão "Motivo de recusa". CONFIRMADO ([F8][F8])
- Desde 01/05/2024 a nota deve sair para o CNPJ 10.864.846/0033-00 (Petsupermarket Comércio de Produtos para Animais Ltda). Até 30/04/2024 valia 20.001.161/0001-07. Nota com o CNPJ antigo é recusada. CONFIRMADO ([F26][F26])
- Outro artigo fala em pagamento de 5 a 10 dias úteis, mas trata de *comissão* e aparece na seção de corretores ([F27][F27]). INFERIDO: não vale para a clínica.

**Coparticipação**

- Exames e anestesias: a Petlove cobra do tutor e faz o repasse. Demais procedimentos: o tutor paga na clínica, na hora. CONFIRMADO ([F16][F16], [F28][F28])
- O valor varia por plano, por versão da tabela e, em alguns casos, por prestador. Pode ser reajustado todo ano. CONFIRMADO ([F29][F29])
- Desde 01/06/2026, quando o tutor compra a antecipação de carência, a coparticipação já está incluída, exceto em locais de coparticipação variável. CONFIRMADO ([F30][F30])
- Procedimento cancelado: quem cobrou devolve. CONFIRMADO ([F5][F5])

**Glosa e recurso**

- O recurso começa no botão "recursar", com os documentos pedidos em "Ação necessária", dentro do prazo do calendário médico. CONFIRMADO ([F9][F9])
- Só existe **um recurso por procedimento glosado**, segundo resposta da própria Petlove que cita o contrato. CONFIRMADO ([F31][F31])
- Motivos citados: dados ou laudo incompletos, falta de prontuário, falta de relatório médico e termo assinado na eutanásia. CONFIRMADO ([F22][F22], [F23][F23], [F32][F32]). Não há lista oficial completa.

**Descontos e antecipação**

- Impostos: o guia de pagamentos tem uma seção "Retenção de Impostos", mas o conteúdo não foi visto. CONFIRMADO que a seção existe ([F33][F33])
- Repasse Já: antecipação opcional para credenciados PJ, em duas janelas por mês, pela plataforma Monkey. Pode ser parcial, com uma nota por pedido, e a taxa é descontada da operação. CONFIRMADO ([F1][F1])
- Fisioterapia e acupuntura no modelo de sessões compradas: há taxa de intermediação, não precisa de nota para o repasse, e o pagamento sai no último dia do mês seguinte. CONFIRMADO ([F19][F19])

## 4. Regras do credenciado

- O contrato é assinado digitalmente e gera o cadastro automaticamente. O texto do contrato não está público. CONFIRMADO ([F34][F34])
- Existem artigos sobre reajuste da tabela de repasse e sobre como pedir a tabela atualizada, mas só os títulos foram vistos ([F34][F34], [F2][F2]).
- O "Manual do Usuário" da central de parceiros é o equivalente ao manual do credenciado. CONFIRMADO ([F2][F2]). Dois artigos dele valem a leitura pelo dono: "Como gerar relatório no Excel para conferir os lançamentos de acordo com o período?" e "Como conferir o valor de repasse e de coparticipação de um lançamento realizado?".
- Sobre relatórios em PDF, a Petlove só publica o que está no item 2 do Resumo.

**Quem recebe por quê**

- Exame de laboratório: recebe a unidade que **analisou**, e não a que só coletou. Quem só coleta lança apenas a coleta. CONFIRMADO ([F6][F6], [F35][F35])
- Veterinário volante: a clínica lança "locação de sala", e não o exame, quando o serviço não está na tabela dela. A contagem é por exame diferente. CONFIRMADO ([F36][F36])
- Internação: existe com pacote e sem pacote. Radiologia é lançada à parte mesmo com pacote. CONFIRMADO ([F37][F37])
- Planos vendidos pelo Banco Inter: a medicação é cobrada direto do tutor, e só a internação sem pacote vai para o sistema. CONFIRMADO ([F38][F38])

## 5. Nomes dos campos

- **Animal:** "nome do pet", "Pet", "número do chip", "microchip" ([F13][F13], [F39][F39])
- **Tutor:** "cliente" no filtro do histórico; "tutor" e "CPF do titular do plano" na requisição de exames ([F13][F13], [F39][F39])
- **Veterinário:** "veterinário" no filtro; "Meus veterinários" no menu ([F13][F13], [F3][F3])
- **Procedimento:** "procedimento", "atendimento" e "serviço", usados quase como sinônimos
- **Valor:** "repasse", "coparticipação", "valor total dos atendimentos aprovados" ([F4][F4], [F2][F2])

As tabelas de cobertura dos planos, em PDF, têm as colunas "Procedimentos", "Coparticipação", "Limites anuais" e "Carências". CONFIRMADO ([F28][F28]). São tabelas para o **tutor**, e não relatórios da clínica, mas ajudam a conhecer a grafia dos procedimentos.

## 6. Problemas relatados e checagens que valem a pena

São relatos publicados, não verificados.

- Clínica reclama de glosa sem indicação do documento que falta e sem reabertura, e diz que a coparticipação cobrada do tutor não chegou a ela ([F31][F31]).
- Tutores relatam pagar a coparticipação de exame na clínica e depois serem cobrados também pela Petlove ([F40][F40]).
- Veterinário reclama do valor de repasse de cirurgias ([F41][F41]).
- Não apareceu relato específico de guia duplicada, mas a auditoria procura repetições e o artigo de cancelamento cita lançamentos duplicados.

**Checagens sugeridas** (todas INFERIDAS a partir dos fatos acima)

1. **Ausente na Petlove, com causa provável.** Antes de chamar de "não lançado", oferecer: exame sem laudo, glosado, cancelado, exame feito por laboratório parceiro ou ainda fora do ciclo.
2. **Extrato de glosa como terceiro arquivo.** Transforma "ausente" em "glosado" e permite avisar que o recurso é único e tem prazo mensal.
3. **Comparar valor por parcela.** Testar o valor da Petlove contra o repasse, contra a coparticipação e contra a soma dos dois antes de apontar divergência.
4. **Coparticipação de exame ou anestesia recebida no caixa.** Pela regra geral, quem cobra é a Petlove. Risco de cobrança dupla do tutor.
5. **Soma dos itens contra o total do PDF** do Relatório Financeiro, antes de emitir a nota.
6. **Duplicidade** por pet, procedimento e dia, sem marcar como erro a locação de sala repetida para exames diferentes.
7. **Atendimento antigo sem pagamento** depois do dia 30 do mês seguinte ao envio da nota.

**Pontos do código atual que esta pesquisa afeta** (lido em 28/12/2026, nada foi alterado)

- `normalize_natureza("Coparticipação")` cai em `OUTRO`, porque não há natureza própria para ela.
- `normalize_status("Glosado")` cai em `DESCONHECIDO`.
- `normalize_status("Finalizado")` vira `REALIZADO`, o que pode estar errado se o arquivo vier da tela de Agendamento.

## 7. API, integrações e marcas

**Dados sem PDF**

- Não há API pública documentada. A busca não encontrou nenhuma.
- **O SimplesVet faz parte do grupo Petlove desde julho de 2025.** CONFIRMADO ([F42][F42])
- O SimplesVet tem um módulo gratuito, para o plano Clínica e Hospital, que separa coparticipação e repasse na venda e tem a tela Gestão Petlove > Conciliação de repasses, com os filtros Conciliados, Não conciliados e Glosados. CONFIRMADO ([F43][F43], [F44][F44]). Ele cobre parte do que o Baby Dog Audit faz, mas a glosa é marcada à mão.
- O Prontuário PRO do Vetsmart se integra por token da clínica e traz cadastro, cobertura, limites e coparticipação. CONFIRMADO ([F25][F25]). Nada indica que exporte o histórico financeiro.

**Marcas em PDFs antigos**

| Marca | O que é | Situação |
|---|---|---|
| Health for Pet / Health4Pet | Plano comprado pela Porto Seguro em 2015 | Virou Porto.Pet (ano 2021 é INFERIDO pela data da notícia). O nome ainda aparece em regras de internação. CONFIRMADO [F45][F45], [F37][F37] |
| Porto.Pet | Marca criada quando a Porto comprou parte da Petlove | Clientes migrados. Não é mais vendida. CONFIRMADO [F45][F45], [F18][F18], [F46][F46] |
| Nofaro | Plano do Sul do Brasil, comprado pela Petlove em 2022 | Migrado para Petlove. CONFIRMADO [F47][F47], [F18][F18] |
| Petlove Saúde | Marca atual | CONFIRMADO [F18][F18] |
| Planos Petlove do Itaú e do Inter | Planos vendidos por bancos, atendidos pela mesma rede | CONFIRMADO [F38][F38], [F48][F48] |

O CNPJ impresso no PDF ajuda a datar o arquivo: 20.001.161/0001-07 indica período até abril de 2024. INFERIDO a partir de [F26][F26].

## Diferenças legítimas de valor

As causas têm fonte nas seções anteriores. O efeito exato no número é INFERIDO, porque nenhum relatório real foi visto.

| Causa | Efeito no valor | Como reconhecer |
|---|---|---|
| Coparticipação paga na clínica (consultas, vacinas e a maioria) | O repasse é menor que o total da venda | SimplesVet = repasse + coparticipação. A diferença bate com a coparticipação do plano |
| Coparticipação cobrada pela Petlove (exames e anestesias) | A clínica não recebe essa parte no caixa. O repasse pode vir maior | Procedimento é exame ou anestesia |
| Antecipação de carência comprada pelo tutor desde 01/06/2026 | Coparticipação zero no caixa | Procedimento em carência ou com limite atingido, liberado por compra no app |
| Coparticipação por plano, versão ou prestador | O mesmo procedimento tem valores diferentes entre pets | Diferença repetida por plano, e não por data |
| Retorno clínico | Coparticipação de R$ 0,00 nos planos consultados ([F49][F49]) | Procedimento com "Retorno" no nome |
| Glosa | O valor some do Relatório Financeiro | Consta no Extrato de glosa |
| Recurso aceito | O valor entra em um ciclo posterior | Atendimento antigo em relatório recente |
| Cancelamento depois de pago | Desconto no relatório seguinte | Valor negativo ou total menor, sem atendimento do mês correspondente |
| Multa por falta do cliente | Valor a favor da clínica, como ajuste no relatório de repasses ([F11][F11]) | Valor na Petlove sem venda no SimplesVet |
| Laboratório parceiro | A clínica recebe só a coleta, e o laboratório recebe o exame | SimplesVet tem o exame, Petlove tem "coleta" |
| Veterinário volante | A clínica recebe a locação de sala | Procedimento "locação de sala" na mesma data |
| Internação com pacote | Vários itens no SimplesVet contra uma linha na Petlove | Procedimento com "+ pacote" |
| Plano do Banco Inter | A medicação existe só no SimplesVet, paga pelo tutor | Internação sem pacote e plano Inter |
| Retenção de impostos | O depósito é menor que a nota | Diferença no total do mês, e não por atendimento |
| Repasse Já | O depósito é menor e chega antes, às vezes em partes | Taxa descontada, mais de uma nota na competência |
| Fisioterapia e acupuntura (sessões compradas) | Taxa de intermediação descontada | Lançadas em menu próprio |
| Reajuste da tabela de repasse | Valor novo a partir de uma data | Mesma diferença em todos os lançamentos após o reajuste |

## Passo a passo: como tirar os PDFs

Antes de começar: entre com um usuário **Administrador** ou **Financeiro**. Os perfis Veterinário e Recepção não veem o relatório financeiro nem o extrato de glosa.

**A. Relatório Financeiro (o que a Petlove aprovou pagar)**

1. Abra `central-de-saude.petlove.com.br` e entre com o login da clínica.
2. No menu do lado esquerdo, clique em **Relatório Financeiro**.
3. Escolha o **Ano** e o **Mês** e clique em **Buscar**.
4. No campo **relatório**, abra o PDF e salve.
5. Clique em **baixar relatório financeiro** e salve o arquivo do Excel também.

> **Confira na tela:** o PDF mostra cada atendimento em uma linha, com pet, data e valor, ou só o total do mês? Se for só o total, precisaremos do Excel para comparar um por um.

**B. Histórico de Atendimentos (tudo o que foi lançado)**

1. No menu do lado esquerdo, clique em **Histórico de Atendimentos**.
2. Filtre pelo **período** que você quer conferir.
3. Clique em **Buscar**.

> **Confira na tela:** existe botão para baixar, exportar ou imprimir? O manual da Petlove fala em gerar Excel por período, mas não conseguimos ver o passo. Anote também os títulos das colunas, do jeito que aparecem.

**C. Extrato de glosa (o que a Petlove recusou)**

1. No menu, clique em **Extrato de glosa**.

> **Confira na tela:** dá para filtrar por mês e baixar? Não encontramos essa informação.

Se algum nome estiver diferente na sua tela, vale o que está na tela. O telefone e WhatsApp de atendimento ao parceiro é (11) 4800-3989.

## Vocabulário para o importador

**Nenhum termo abaixo está confirmado como cabeçalho de coluna.** CONFIRMADO aqui significa que a Petlove usa a palavra em um filtro, menu, campo ou artigo. Use como sugestão de associação, sempre com confirmação do usuário.

| Campo nosso | Termo na Petlove | Situação | URL |
|---|---|---|---|
| paciente | nome do pet (filtro do Histórico) | CONFIRMADO | https://petlovesaude.zendesk.com/hc/pt-br/articles/16843628349339 |
| paciente | Pet (campo "Localizar Pet") | CONFIRMADO | https://petlovesaude.zendesk.com/hc/pt-br/articles/13377217192475 |
| paciente | beneficiário | CONFIRMADO. O artigo separa "beneficiário (microchip do pet)" de "tutor (CPF do responsável pelo plano)" | https://rdsaude.zendesk.com/hc/pt-br/articles/25064809259163 |
| tutor | cliente (filtro do Histórico) | CONFIRMADO | https://petlovesaude.zendesk.com/hc/pt-br/articles/16843628349339 |
| tutor | tutor; titular do plano (requisição de exames) | CONFIRMADO | https://rdsaude.zendesk.com/hc/pt-br/articles/36644204153627 |
| data | período (filtro do Histórico) | CONFIRMADO como filtro. O nome da coluna de data é desconhecido | https://petlovesaude.zendesk.com/hc/pt-br/articles/16843628349339 |
| data | Ano, Mês (filtros do Relatório Financeiro) | CONFIRMADO. Indicam o ciclo, e não a data do atendimento | https://petlovesaude.zendesk.com/hc/pt-br/articles/13369658275227 |
| veterinario | veterinário (filtro do Histórico) | CONFIRMADO | https://petlovesaude.zendesk.com/hc/pt-br/articles/16843628349339 |
| procedimento | procedimento (campo "pesquise um procedimento") | CONFIRMADO | https://rdsaude.zendesk.com/hc/pt-br/articles/25064809259163 |
| procedimento | serviço; atendimento | INFERIDO: usados como sinônimos nos artigos | https://rdsaude.zendesk.com/hc/pt-br/articles/25517543347867 |
| valor | valor de repasse (título de artigo do manual) | CONFIRMADO | https://rdsaude.zendesk.com/hc/pt-br/categories/24842350625947 |
| valor | valor total dos atendimentos aprovados (PDF) | CONFIRMADO. É o total do mês, e não o valor de um item | https://rdsaude.zendesk.com/hc/pt-br/articles/25325501862427 |
| status | glosado; aprovado | CONFIRMADO como termos, sem coluna confirmada | https://rdsaude.zendesk.com/hc/pt-br/articles/24901654918299 |
| status | Finalizado (Agendamento) | CONFIRMADO. Não prova que o atendimento aconteceu | https://rdsaude.zendesk.com/hc/pt-br/articles/25064809259163 |
| natureza_valor | repasse; coparticipação | CONFIRMADO como termos | https://rdsaude.zendesk.com/hc/pt-br/categories/24842350625947 |
| natureza_valor | ajuste (multa por falta, no relatório de repasses) | CONFIRMADO | https://rdsaude.zendesk.com/hc/pt-br/articles/25064809259163 |
| natureza_valor | glosa | CONFIRMADO | https://rdsaude.zendesk.com/hc/pt-br/articles/25424673657115 |
| id_externo | nenhum termo encontrado | Não confirmado | |

**Cuidado com o id_externo:** "número do chip" ou "microchip" identifica o **pet**, e não o atendimento. Se for associado a `id_externo`, todo pet que voltar à clínica vai parecer duplicado. O mesmo vale para "lote", que identifica o faturamento do mês.

## O que não foi possível confirmar

- Os cabeçalhos reais das colunas de qualquer relatório da Petlove.
- Se o PDF do Relatório Financeiro lista cada atendimento ou só o total.
- Se o Histórico e o Extrato de glosa exportam em PDF.
- Se o Excel inclui os glosados.
- Se o valor mostrado pela Petlove é bruto, só repasse ou repasse mais coparticipação.
- Se existe número de guia ou outro identificador único por atendimento.
- A lista de status e a lista de motivos de glosa.
- Código de procedimento e tabela de repasse.
- Prazos de cancelamento e de recurso, datas do calendário 2026 e regra de retenção de impostos.
- O contrato do credenciado.
- Se há confirmação do atendimento pelo tutor por token.

**O que resolve quase tudo:** um PDF e um Excel reais do mesmo mês, mais uma foto da tela do Histórico e do Extrato de glosa, com os dados pessoais cobertos.

**Sites que o ambiente bloqueou:** `www.petlove.com.br`, `saude.petlove.com.br`, `central-de-saude.petlove.com.br`, `ajuda.petlove.com.br`, `www.nofaro.com.br` e `www.portopet.com.br`. As centrais de ajuda (`rdsaude.zendesk.com` e `petlovesaude.zendesk.com`) não foram testadas direto e só foram lidas pela busca. Liberar essas duas permitiria ler os artigos completos.

## Fontes

Consultadas pela ferramenta de busca em 28/12/2026.

| Nº | Página |
|---|---|
| F1 | [Repasse Já, novidade para credenciados PJ][F1] |
| F2 | [Manual do Usuário, central de parceiros][F2] |
| F3 | [Tela inicial e criação de usuários][F3] |
| F4 | [Instruções para realização da microchipagem][F4] |
| F5 | [Como cancelar procedimentos lançados pelo plano][F5] |
| F6 | [Orientações sobre o repasse dos exames laboratoriais][F6] |
| F7 | [Como funciona o calendário de pagamentos][F7] |
| F8 | [FAQ do calendário de pagamento mensal][F8] |
| F9 | [O que é recurso de glosa][F9] |
| F10 | [O que é auditoria de contas médicas][F10] |
| F11 | [Menu Agendamento][F11] |
| F12 | [Como incluir Nota Fiscal ou RPA no sistema][F12] |
| F13 | [Como consulto meu histórico de atendimentos][F13] |
| F14 | [Como cancelar um procedimento ou exame][F14] |
| F15 | [Como realizar alteração cadastral do credenciado][F15] |
| F16 | [Como consultar os valores de coparticipação][F16] |
| F17 | [Como encontro o cadastro do cliente para atendimento][F17] |
| F18 | [Meu plano Porto.Pet/Nofaro foi migrado para Petlove][F18] |
| F19 | [Serviços Petlove: fisioterapia e acupuntura][F19] |
| F20 | [Análise prévia antes do procedimento][F20] |
| F21 | [Como solicitar exames para radiologia][F21] |
| F22 | [Procedimento cirúrgico de piometra][F22] |
| F23 | [Internações][F23] |
| F24 | [Como solicitar vacinas][F24] |
| F25 | [Integração do Prontuário PRO Vetsmart][F25] |
| F26 | [Comunicado sobre o novo CNPJ][F26] |
| F27 | [Relatório financeiro e nota fiscal, seção de corretores][F27] |
| F28 | [Tabela de procedimentos de um plano Petlove, PDF][F28] |
| F29 | [Termos e Condições Gerais do plano, PDF][F29] |
| F30 | [Como antecipo a carência de procedimentos][F30] |
| F31 | [Reclame Aqui: glosa e falta de repasse][F31] |
| F32 | [Eutanásia][F32] |
| F33 | [Guia completo: gestão de pagamentos][F33] |
| F34 | [Contrato, seção da central de parceiros][F34] |
| F35 | [Processo para solicitação de exames laboratoriais][F35] |
| F36 | [Locação da sala para o atendimento volante][F36] |
| F37 | [Cobertura de internação + pacote][F37] |
| F38 | [Petlove + Banco Inter][F38] |
| F39 | [Requisição médica para exames][F39] |
| F40 | [Reclame Aqui: coparticipação cobrada duas vezes][F40] |
| F41 | [Reclame Aqui: veterinário credenciado][F41] |
| F42 | [Petlove + SimplesVet: entenda a parceria][F42] |
| F43 | [SimplesVet: guia do controle do plano Petlove][F43] |
| F44 | [SimplesVet: conciliar os repasses da Petlove][F44] |
| F45 | [CNN Brasil: Porto Seguro e Petlove criam a Porto.Pet][F45] |
| F46 | [Incluir outro pet no plano Porto.Pet][F46] |
| F47 | [InfoMoney: Petlove compra Nofaro][F47] |
| F48 | [Agora a Petlove está no Banco Itaú][F48] |
| F49 | [Coberturas do plano Petlove Completo em São Paulo][F49] |

[F1]: https://www.petlove.com.br/repasse-ja
[F2]: https://rdsaude.zendesk.com/hc/pt-br/categories/24842350625947-Manual-do-Usu%C3%A1rio
[F3]: https://rdsaude.zendesk.com/hc/pt-br/articles/24896548213659-Tela-Inicial-e-Cria%C3%A7%C3%A3o-de-usu%C3%A1rios
[F4]: https://rdsaude.zendesk.com/hc/pt-br/articles/25325501862427-Instru%C3%A7%C3%B5es-para-realiza%C3%A7%C3%A3o-da-microchipagem
[F5]: https://rdsaude.zendesk.com/hc/pt-br/articles/25517543347867-Como-cancelar-um-ou-mais-procedimentos-lan%C3%A7ados-pelo-plano
[F6]: https://rdsaude.zendesk.com/hc/pt-br/articles/24901654918299-Orienta%C3%A7%C3%B5es-sobre-o-repasse-dos-exames-laboratoriais
[F7]: https://rdsaude.zendesk.com/hc/pt-br/articles/25526163467163-Como-funciona-o-calend%C3%A1rio-de-pagamentos-Petlove
[F8]: https://rdsaude.zendesk.com/hc/pt-br/articles/26851849065883-FAQ-Calend%C3%A1rio-de-pagamento-mensal
[F9]: https://rdsaude.zendesk.com/hc/pt-br/articles/25424673657115-O-que-%C3%A9-recurso-de-glosa
[F10]: https://rdsaude.zendesk.com/hc/pt-br/articles/25423315152027-O-que-%C3%A9-auditoria-de-contas-m%C3%A9dicas-e-qual-sua-import%C3%A2ncia
[F11]: https://rdsaude.zendesk.com/hc/pt-br/articles/25064809259163-Menu-Agendamento
[F12]: https://petlovesaude.zendesk.com/hc/pt-br/articles/13369658275227-Como-incluir-Nota-Fiscal-ou-RPA-no-sistema
[F13]: https://petlovesaude.zendesk.com/hc/pt-br/articles/16843628349339-Como-consulto-meu-hist%C3%B3rico-de-atendimentos
[F14]: https://petlovesaude.zendesk.com/hc/pt-br/articles/13355034266011-Como-cancelar-um-procedimento-ou-exame
[F15]: https://petlovesaude.zendesk.com/hc/pt-br/articles/27211284923803-Como-realizar-altera%C3%A7%C3%A3o-cadastral-do-credenciado
[F16]: https://petlovesaude.zendesk.com/hc/pt-br/articles/13507622871451-Como-consultar-os-valores-de-coparticipa%C3%A7%C3%A3o
[F17]: https://petlovesaude.zendesk.com/hc/pt-br/articles/13377217192475-Como-encontro-o-cadastro-do-cliente-para-atendimento
[F18]: https://petlovesaude.zendesk.com/hc/pt-br/articles/12582183738011-Meu-plano-Porto-Pet-Nofaro-foi-migrado-para-Petlove-e-agora-O-que-mudou
[F19]: https://rdsaude.zendesk.com/hc/pt-br/articles/29461329671963-Servi%C3%A7os-Petlove-Fisioterapia-e-Acupuntura
[F20]: https://petlovesaude.zendesk.com/hc/pt-br/articles/28235590605723-%C3%89-poss%C3%ADvel-solicitar-uma-an%C3%A1lise-pr%C3%A9via-antes-da-realiza%C3%A7%C3%A3o-do-procedimento
[F21]: https://rdsaude.zendesk.com/hc/pt-br/articles/25571043068571-Como-solicitar-exames-para-radiologia
[F22]: https://rdsaude.zendesk.com/hc/pt-br/articles/38707612836123-Procedimento-cir%C3%BArgico-de-Piometra
[F23]: https://rdsaude.zendesk.com/hc/pt-br/articles/25569889831195-Interna%C3%A7%C3%B5es
[F24]: https://rdsaude.zendesk.com/hc/pt-br/articles/25568063535259-Como-solicitar-vacinas
[F25]: https://rdsaude.zendesk.com/hc/pt-br/articles/37695480824987-Nova-funcionalidade-no-ar-integra%C3%A7%C3%A3o-Prontu%C3%A1rio-PRO-Vetsmart-com-o-Plano-de-Sa%C3%BAde-Petlove
[F26]: https://rdsaude.zendesk.com/hc/pt-br/articles/26851537919643-Refor%C3%A7o-de-Comunicado-Novo-CNPJ-Petlove
[F27]: https://petlovesaude.zendesk.com/hc/pt-br/articles/15370351394715-Como-visualizar-meu-relat%C3%B3rio-financeiro-e-inserir-Nota-Fiscal-ou-RPA
[F28]: https://health-production.petlove.com.br/plan-coverage/petlove_leve_hRxifGglYfoB.pdf
[F29]: https://health-production.petlove.com.br/plan-contracts/1963c2b3673e448d7c1c88bab7c772e2.pdf
[F30]: https://petlovesaude.zendesk.com/hc/pt-br/articles/7516891158683-Como-antecipo-a-car%C3%AAncia-de-procedimentos
[F31]: https://www.reclameaqui.com.br/porto-pet-saude/problemas-com-glosa-de-procedimentos-e-falta-de-repasse-de-valores_-NY4qro3_G_BIc0y/
[F32]: https://rdsaude.zendesk.com/hc/pt-br/articles/25569266660763-Eutan%C3%A1sia
[F33]: https://rdsaude.zendesk.com/hc/pt-br/sections/57644843447067-Guia-Completo-Processo-de-Pagamentos
[F34]: https://rdsaude.zendesk.com/hc/pt-br/sections/24886854932891-Contrato
[F35]: https://rdsaude.zendesk.com/hc/pt-br/articles/24900012166939-Como-funciona-o-processo-para-solicita%C3%A7%C3%A3o-de-exames-laboratoriais
[F36]: https://rdsaude.zendesk.com/hc/pt-br/articles/25555426852123-Como-funciona-a-loca%C3%A7%C3%A3o-da-sala-para-o-atendimento-volante
[F37]: https://rdsaude.zendesk.com/hc/pt-br/articles/32633135469083-Cobertura-de-interna%C3%A7%C3%A3o-pacote
[F38]: https://rdsaude.zendesk.com/hc/pt-br/articles/26851108987803-Petlove-Banco-Inter-saiba-mais
[F39]: https://rdsaude.zendesk.com/hc/pt-br/articles/36644204153627-Requisi%C3%A7%C3%A3o-M%C3%A9dica-para-Exames
[F40]: https://www.reclameaqui.com.br/porto-pet-saude/cobranca-duplicada-de-coparticipacao-em-exames-veterinarios-via-plano-petlove_mWFqoEgsyN2U2vmK/
[F41]: https://www.reclameaqui.com.br/porto-pet-saude/veterinario-credenciado_mYYHDnakcAd4t3SU/
[F42]: https://rdsaude.zendesk.com/hc/pt-br/articles/46078789133723-Petlove-SimplesVet-entenda-a-parceria
[F43]: https://suporte.simples.vet/pt-BR/articles/12983142-guia-completo-controle-do-plano-de-saude-petlove
[F44]: https://suporte.simples.vet/pt-BR/articles/15003362-licao-5-como-acompanhar-e-conciliar-os-repasses-da-petlove
[F45]: https://www.cnnbrasil.com.br/economia/macroeconomia/porto-seguro-compra-fatia-da-petlove-e-cria-nova-marca-de-plano-de-saude-de-pets/
[F46]: https://petlovesaude.zendesk.com/hc/pt-br/articles/12681595870491-Adotei-mais-um-pet-consigo-incluir-ele-no-meu-plano-Porto-Pet
[F47]: https://www.infomoney.com.br/negocios/petlove-compra-nofaro-e-dispara-como-lider-de-planos-de-saude-para-pets/
[F48]: https://rdsaude.zendesk.com/hc/pt-br/articles/27853765766427-Agora-a-Petlove-est%C3%A1-no-Banco-Ita%C3%BA
[F49]: https://saude.petlove.com.br/plano-de-saude-pet/coberturas/sp/sao-paulo-e-regiao/petlove-completo
