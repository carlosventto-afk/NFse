# Pedidos de Serviço (Entrega 1 de 3: Stone → emissão → e-mail)

Projeto maior, dividido em três entregas sequenciais, cada uma com design, plano e deploy próprios:
1. **Pedidos de Serviço** (este documento).
2. Sincronização diária das vendas da Stone pela API de Conciliação (precedida de teste descartável com a chave real).
3. Envio de XML + PDF oficial por e-mail (cliente, emitente, contador).

## Intenção
A empresa quer decidir, por empresa, se as vendas da Stone viram nota de serviço sozinhas (automático) ou só depois de alguém aprovar (semi-automático). Esta entrega cria a fila de aprovação e a configuração; a Stone (entrega 2) e o e-mail (entrega 3) vão se apoiar nela.

## Objetivos
- Tela própria **Pedidos de Serviço**, com uma linha por venda aguardando decisão.
- **Aprovar** (individual ou selecionados) transforma o pedido em nota de serviço: vai para a fila de emissão que já existe.
- **Recusar** (individual ou selecionados) tira o pedido da fila sem emitir.
- Antes de aprovar, o operador pode **vincular um cliente** e **ajustar a descrição**. Cliente vinculado é o que permitirá e-mail ao cliente na entrega 3.
- Configuração por empresa: **modo de emissão das vendas da Stone** = `manual` (padrão) ou `automatico`.
- No modo automático, o pedido nasce já aprovado (entra direto na emissão). Quem cria pedidos (hoje: importação de CSV; depois: sincronização Stone) consulta o modo da empresa por uma função única.

## Não objetivos
- Buscar vendas na Stone (entrega 2). Esta entrega só é alimentada pelo CSV já existente.
- Enviar e-mail (entrega 3).
- Pedidos de NF-e/NFC-e: só NFS-e.
- Alterar valor ou data da venda.

## Anti-objetivos
- Perder a idempotência por `stone_charge_id`: pedido recusado **não pode ser apagado**, senão a próxima sincronização recria o pedido.
- Aprovar o mesmo pedido duas vezes e emitir nota duplicada.
- Uma empresa enxergar ou aprovar pedido de outra.

## Estado atual (recon)
- Venda do CSV vira `Emissao` com status `aguardando_emissao`, cliente padrão `eh_padrao_csv`, idempotente por `(empresa_id, stone_charge_id)` (`app/routers/emissoes.py`, importação ~linha 415).
- `POST /emissoes/{id}/emitir` e `/emissoes/emitir-lote` já mudam `aguardando_emissao` (ou `rejeitada`) para `pendente`; o worker emite.
- A importação reserva série/número no momento da criação, antes de qualquer aprovação.
- A aba "Aguardando emissão" de `EmissoesPage.tsx` mostra esses itens.
- `Empresa` não tem nenhuma configuração de modo.

## Abordagens consideradas
- **A. Tela própria sobre a mesma tabela `emissoes` (escolhida pelo usuário).** Pedido = `Emissao` em `aguardando_emissao`; nova tela e endpoints dedicados. Vantagem: reaproveita todo o pipeline e a idempotência; permite vincular cliente antes de aprovar. Custo: duas telas mostram as mesmas notas.
- **B. Só renomear a aba e adicionar o campo de modo.** Menor, mas sem vínculo de cliente antes da emissão; descartada.
- Descartada: tabela separada de pedidos copiada para `emissoes` na aprovação (duplica dados e idempotência sem ganho).

## Design
**Decisões do usuário:** abordagem A; modo por empresa; aprovação individual ou em bloco; pedido aprovado vira nota de serviço.

**Chamadas minhas (revisar):**
1. **Novo valor de `StatusEmissao`** (ex.: `recusado`) para o pedido recusado. Fica no banco, fora das listas de notas e do painel, e a idempotência por `stone_charge_id` continua valendo. Recusado pode ser **reaberto** (volta a `aguardando_emissao`).
2. Série/número passam a ser reservados **na aprovação**, não na criação, para recusas não deixarem buracos na numeração. Colunas `serie`/`numero` já são anuláveis. O construtor deve conferir que o worker e a tela de notas aceitam pedido sem número e manter o comportamento atual da importação por CSV no modo manual se a mudança for arriscada (nesse caso, reservar na criação e aceitar o buraco, registrando a decisão).
3. Campo novo `Empresa.modo_emissao_stone` (`manual` | `automatico`, padrão `manual`), editado na tela de dados da empresa.
4. Endpoints novos em `/api/pedidos-servico`: `GET` (lista paginada, filtro por status aguardando/recusado e período), `PATCH /{id}` (cliente_id, descricao; só enquanto aguardando), `POST /aprovar` e `POST /recusar` recebendo `{ids}` e devolvendo `{processadas, puladas}` (mesmo padrão de `emitir-lote`). Aprovação é atômica por pedido e só age sobre `aguardando_emissao` (segunda aprovação concorrente vira "pulada").
5. Função `criar_pedido_servico(session, empresa, dados)` única, usada pela importação CSV e, na entrega 2, pela sincronização Stone. Cria `aguardando_emissao`; se `modo_emissao_stone == automatico`, já aprova (reserva número e põe `pendente`).
6. Frontend: item de menu **Pedidos de Serviço** com contador de pendentes; tabela com seleção, painel lateral para editar cliente/descrição; botões Aprovar, Aprovar selecionados, Recusar. A aba "Aguardando emissão" da tela de notas continua existindo e aponta para os mesmos registros.

**Deixado ao construtor:** nome do status novo, layout da tabela, texto das mensagens, paginação, migração Alembic.

## Testes esperados
Isolamento por empresa; aprovação individual e em bloco (inclui já aprovado = pulado); recusa não apaga e mantém idempotência na reimportação do CSV; reabrir recusado; modo automático cria já pendente; PATCH rejeitado fora de `aguardando_emissao`; numeração sem buracos após recusa; e2e Playwright com API simulada (build + preview).
