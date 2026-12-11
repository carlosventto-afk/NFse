# Rascunhos das telas Emitir NF-e e Emitir NFC-e

## Por quê

Hoje a tela de emissão (NF-e modelo 55 e NFC-e modelo 65, mesma tela
`EmissaoNfePage`) não guarda nada: se a internet cai, o computador desliga
ou a pessoa fecha a aba, o preenchimento se perde. O usuário quer:

1. que o sistema salve sozinho, de tempos em tempos, enquanto a nota não é
   emitida, para voltar e continuar de onde parou;
2. poder salvar de propósito para terminar depois, inclusive por outra
   pessoa ou de outro computador.

## Objetivos

- Salvamento automático local (navegador) de tudo que foi preenchido, sem
  depender de internet, que sobrevive ao fechar a aba e desligar o PC.
- Botão **Salvar rascunho** que grava no servidor, visível para todos os
  usuários da empresa, e continua sendo atualizado automaticamente depois.
- Lista de rascunhos com Continuar e Excluir.

## Não objetivos

- Nota avulsa (NFS-e): fica para depois, junto com a "nota simplificada"
  da outra frente de trabalho (`docs/superpowers/specs/2026-12-08-servicos-e-nota-simplificada-design.md`),
  que reescreve aquela tela.
- Edição simultânea do mesmo rascunho por duas pessoas: vale o último que
  salvou (sem trava nem mesclagem).
- Rascunho reservar número de nota.

## Anti-objetivos

- Queimar número de NF-e/NFC-e por causa de rascunho.
- Emitir a partir de um rascunho e o rascunho continuar na lista (nota
  emitida duas vezes por engano).
- Perder o que foi digitado por causa de um rascunho do servidor mais antigo
  sobrescrevendo o local.

## Abordagens consideradas

| Abordagem | Prós | Contras |
|---|---|---|
| A. Só navegador (localStorage) | Sem banco; funciona offline | Não aparece em outro computador nem para outro usuário |
| B. Só servidor | Qualquer computador | Sem internet não salva; tabela nova |
| **C. Os dois (escolhida pelo usuário)** | Automático local cobre queda de internet/PC; servidor cobre continuar em outro lugar | Duas fontes a reconciliar; tabela nova |

## Desenho

### Dados do rascunho

O conteúdo é o estado do formulário, como JSON:
`{ cliente_id, itens: [{produto_id, quantidade, valor_unitario_override,
cfop_override, aliquota_interna_destino}], natureza_operacao,
indicador_presenca, modalidade_frete, forma_pagamento,
informacoes_complementares }`. O backend não interpreta o conteúdo (só
limita tamanho a 64 KB e exige objeto JSON); quem valida é a emissão, como
hoje.

### Backend

Tabela `rascunhos_nfe` (migração nova; `down_revision` = head atual do
master, `e5c2a7b9d436`):

- `id` uuid PK; `empresa_id` FK empresas, NOT NULL;
- `modelo` int NOT NULL (55 ou 65);
- `dados` JSONB NOT NULL;
- `resumo` varchar(120) NOT NULL (gerado pelo frontend, ex.
  "NFC-e · 1 item · R$ 116,00");
- `criado_por_id` / `atualizado_por_id` FK usuarios;
- `criado_em` / `atualizado_em` timestamptz.

Rotas em `/api/rascunhos-nfe`, todas com `get_empresa_ativa` e sempre
filtradas pela empresa ativa (rascunho de outra empresa = 404):

- `GET ?modelo=` lista (mais recente primeiro), sem `dados`;
- `GET /{id}` devolve com `dados`;
- `POST` cria; `PUT /{id}` substitui `dados`/`resumo` e atualiza
  `atualizado_*`; `DELETE /{id}`.

Emissão: `EmissaoNfeIn` ganha `rascunho_id` opcional. Se vier, o rascunho
da empresa é apagado **no mesmo commit** que cria a emissão (nunca fica
rascunho de nota já emitida). Se o `rascunho_id` não existir na empresa,
a emissão é **recusada com 409** ("esta nota já foi emitida a partir deste
rascunho, ou ele foi excluído — confira em Notas NF-e"): é a proteção
contra nota em dobro quando a resposta da primeira emissão se perde e a
pessoa clica de novo. Na tela, o 409 mostra essa mensagem e desliga o
vínculo com o rascunho; emitir de novo passa a ser decisão explícita.

### Frontend

- **Salvamento local:** uma cópia por rascunho, para duas notas nunca se
  sobrescreverem: chave `nfe.rascunho.<empresa_id>.<usuario_id>.<modelo>.novo`
  para a nota ainda não salva no servidor e
  `nfe.rascunho.<empresa_id>.<usuario_id>.<modelo>.<rascunho_id>` para cada
  rascunho do servidor. Conteúdo `{ salvo_em, dados }`. Grava ~2 s depois da
  última alteração (debounce). Ao salvar no servidor pela primeira vez, a
  cópia `.novo` passa para a chave do rascunho criado.
- **Ao abrir a tela sem rascunho:** se houver cópia `.novo` não vazia,
  mostra a faixa "Você tem uma nota não emitida, de hoje às 10:42 —
  Continuar | Descartar". **Descartar** apaga só a cópia local.
- **Ao abrir pela lista** (`?rascunho=<id>`): carrega do servidor; se a
  cópia local daquele rascunho tiver `salvo_em` mais novo que o
  `atualizado_em` do servidor, usa a local e avisa "com alterações deste
  computador ainda não enviadas".
- **Rascunho que sumiu do servidor** (emitido ou excluído por outra pessoa):
  `GET`/`PUT` devolvem 404. A tela não recria sozinha: mostra "Este rascunho
  foi emitido ou excluído por outra pessoa" com **Descartar** e
  **Salvar como novo rascunho** (decisão de quem está na tela, para não
  duplicar nota nem perder o digitado).
- **Ao emitir:** antes de enviar, a tela para os timers de sincronização;
  depois do sucesso, apaga a cópia local daquele rascunho/`.novo`. Assim
  nenhum `PUT` atrasado ressuscita o rascunho.
- **Excluir na lista:** `DELETE` no servidor e apaga a cópia local daquele
  rascunho neste navegador.
- **Salvar rascunho:** botão ao lado de Emitir. Cria (POST) ou atualiza
  (PUT) e mostra "Rascunho salvo às 10:45". Depois disso, enquanto a tela
  estiver aberta, atualiza no servidor a cada ~30 s se houve alteração;
  falha de rede não mostra erro intrusivo (fica "não sincronizado —
  salvo neste computador").
- **Lista:** aba **Rascunhos** em Notas NF-e, com tipo (NF-e/NFC-e),
  resumo, quem salvou e quando, e ações Continuar (abre
  `/emitir-nfe?rascunho=<id>` ou `/emitir-nfce?rascunho=<id>`) e Excluir.
- **Emitir:** envia `rascunho_id` quando a tela veio de um rascunho.

## Decidido pelo usuário

- Abordagem C; escopo NF-e e NFC-e; nota avulsa depois.
- Construir agora sobre o master atual (não esperar a frente de serviços e
  nota simplificada, branch `feat/servicos-nota-simplificada`). Quem mesclar
  por último leva o "apagar rascunho" para dentro de
  `app/criacao_emissoes.py` daquela frente e reordena as migrações.
- Rascunho visível para os usuários da empresa (pode ser continuado por
  outra pessoa/computador).

## Chamadas minhas (corrigíveis)

- Debounce local 2 s; sincronização com servidor 30 s.
- Resumo gerado no frontend; lista na aba Rascunhos de Notas NF-e.
- Último que salva vence; sem trava.
- Apagar o rascunho no backend junto com a emissão (atômico).

## Fica para o implementador

- Layout exato da faixa e da aba; textos finais.
- Ordem das migrações: a outra frente também cria migração a partir de
  `e5c2a7b9d436`; quem mesclar por último ajusta o `down_revision`.
