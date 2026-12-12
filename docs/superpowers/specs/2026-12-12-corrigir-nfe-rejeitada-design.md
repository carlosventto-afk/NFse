# Corrigir e reenviar NF-e/NFC-e rejeitada — design curto

**Por quê:** a primeira NFC-e de homologação foi rejeitada e o usuário precisa corrigir a nota e reenviar sem perder o número. Escopo aprovado: só NF-e e NFC-e (NFS-e fica para depois).

## Decidido
- Nota **rejeitada** (sem protocolo, ou seja, não denegada) ganha duas ações na Gestão de notas: **Corrigir** e **Reenviar agora**.
- **Corrigir** abre Emitir NF-e/NFC-e preenchida com os dados da nota (`?nota=<id>`); enviar **atualiza a mesma nota** (mesma série/número) e a recoloca na fila na hora. Sem rascunho nesse modo.
- **Reenviar agora** recoloca na fila sem esperar a próxima tentativa automática (para quando só o cadastro foi corrigido).
- Motivo da rejeição aparece legível ("código: mensagem"), não o JSON cru — vale para NF-e, NFC-e e NFS-e.

## Achado que muda o worker (chamada minha)
A SEFAZ rejeita NFC-e com dhEmi mais de 5 minutos antes do recebimento (rejeição 704). Hoje o worker prende dhEmi em `criado_em` em toda tentativa, então qualquer NFC-e reenviada depois de 5 min seria rejeitada. Para **NFC-e**, o dhEmi passa a ser o momento do envio. A chave (que tem AAMM) pode mudar se o mês virar; isso só acontece depois de a SEFAZ confirmar 217 (chave antiga não existe lá), então é seguro — o bloqueio CHAVE_DIVERGENTE continua valendo para NF-e (modelo 55), que tolera atraso maior.

## Regras do backend
- `GET /api/emissoes-nfe/{id}`; `PUT /api/emissoes-nfe/{id}` (corpo = EmissaoNfeIn, mesmo modelo; mesmas validações da criação); `POST /api/emissoes-nfe/{id}/reenviar`.
- Só para status `rejeitada` sem `protocolo_autorizacao`; senão 409. Linha travada com FOR UPDATE.
- Corrigir troca os itens e campos, volta a `pendente`, limpa `erros`/`proxima_tentativa_em`, zera `tentativas_reemissao`. Chave/XML gravados ficam: o worker consulta a SEFAZ antes de reenviar (fluxo existente).

## Fora do escopo
NFS-e; editar nota autorizada (isso é carta de correção/cancelamento).
