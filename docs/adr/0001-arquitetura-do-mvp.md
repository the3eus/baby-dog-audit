# ADR 0001 — Arquitetura do MVP

- **Status:** aceito
- **Data:** 2026-12-08

## Contexto

A clínica precisa conferir os registros do SimplesVet com os da Central de Saúde Petlove. Os
arquivos reais ainda não estão disponíveis, os dados são pessoais (tutores) e de saúde animal, e
a primeira versão não pode alterar nada nos sistemas de origem.

## Decisões

1. **App local (Streamlit + SQLite), sem servidor na nuvem.** Custo zero, sem tráfego de dados
   pessoais, instalação simples em uma estação de trabalho. *Aceito:* sem acesso simultâneo de
   várias pessoas e sem login.
2. **Núcleo separado da interface** (`babydog_audit/`). O motor é testável sem interface, e as
   automações futuras (Playwright, n8n) só precisam produzir arquivos para o mesmo importador.
3. **Mapeamento manual de colunas por perfil**, sem presumir os nomes reais das colunas. As
   sugestões usam palavras genéricas e precisam ser confirmadas. Custo aceito: um passo manual na
   primeira importação de cada perfil (o mapeamento fica salvo).
4. **Conciliação 1:1 gulosa pelo maior score**, em vez da atribuição ótima (método húngaro).
   É simples de explicar ao usuário, tem custo O(n·k) com bloqueio por data e dá o mesmo resultado
   na prática quando os scores estão bem separados. Quando não estão, a detecção de ambiguidade
   manda o caso para revisão humana. Revisitar se aparecerem muitos casos ambíguos com dados reais.
5. **Travas além do score:** o nível forte exige paciente e tutor compatíveis; pares com paciente
   e tutor muito diferentes são descartados. Isso evita que data, serviço e valor iguais (comuns
   em consultas) produzam falsos pareamentos.
6. **Auditoria financeira separada por natureza do valor.** Autorizado, recebimento, ajuste e
   comissão nunca são comparados entre si. Uma natureza sem contraparte no outro arquivo vira
   ocorrência informativa, e não "ausente".
7. **Rastreabilidade:** a linha original de cada arquivo fica em JSON (`registros_brutos`), cada
   importação guarda o hash SHA-256 do arquivo, cada auditoria guarda uma cópia das regras usadas e
   as revisões só aceitam inclusões (um gatilho no banco impede alterações).

## Alternativas consideradas

- *Aplicação web com banco em nuvem:* rejeitada nesta fase (custo, LGPD, complexidade).
- *Comparar só pelo nome do paciente:* rejeitada (homônimos e falsos pareamentos).
- *Fixar os layouts do SimplesVet e da Petlove no código:* rejeitada enquanto não houver arquivos reais.

## Riscos aceitos

- A calibragem com dados reais ainda está pendente.
- O SQLite não é criptografado. Mitigação: criptografia de disco do sistema operacional.
