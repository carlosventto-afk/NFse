# Gestão de notas — design curto

**Por quê:** o usuário quer um lugar só para acompanhar todas as notas, separado por documento, em vez de "Emissões" (NFS-e) e "Notas NF-e" (NF-e + NFC-e misturadas).

**Decidido pelo usuário:** a tela Emissões vira a aba NFS-e (opção 1); nome "Gestão de notas"; abas NFS-e, NF-e, NFC-e.

## Abordagens
1. **(escolhida) Uma rota `/notas?documento=nfse|nfe|nfce`** com página casca que renderiza a lista de NFS-e (EmissoesPage atual) ou a lista de NF-e filtrada por modelo (NotasNfePage atual). Reaproveita as telas inteiras.
2. Rotas separadas `/notas/nfse` etc. — equivalente, mais rotas sem ganho.
3. Lista unificada com coluna de documento — descartada: NFS-e tem lote, filtro de data e "Aguardando emissão", que não existem em NF-e.

## Design
- `/notas` com barra de abas de documento no topo; aba no parâmetro `documento`. Os parâmetros próprios de cada aba (ex.: `status` da NFS-e) convivem no mesmo endereço.
- Só aparecem as abas dos documentos que a empresa usa (`emite_nfse`, `emite_nfe`, `emite_nfce` de `/empresas/ativa`). Com só uma, a barra de documento some.
- Sem `documento`: NFS-e; se a empresa não emite NFS-e, a primeira aba disponível. Valor inválido cai na mesma regra.
- Aba NFS-e: EmissoesPage inteira (lote, filtro de data, situações).
- Abas NF-e/NFC-e: NotasNfePage com prop `modelo` (55|65): lista, contagens e rascunhos só daquele modelo; botão do cabeçalho "Emitir NF-e" ou "Emitir NFC-e" conforme a aba.
- Menu: "Emissões" e "Notas NF-e" viram um item "Gestão de notas" (`/notas`), termos de busca incluem emissoes, nfse, nfe, nfce, danfe, cupom, rascunho.
- Redirecionamentos: `/emissoes` → `/notas?documento=nfse` (preservando a query, ex. `?status=rejeitada` do Painel); `/notas-nfe` → `/notas?documento=nfe`.
- Links internos que apontam para `/emissoes` ou `/notas-nfe` passam a apontar para `/notas?documento=...`.

## Junto (commit separado)
- Topo mostra o e-mail do usuário: token ganha claim `email`; o front exibe `payload.email ?? payload.sub` (tokens antigos mostram o id até o próximo login).

## Fora do escopo
Mudar colunas/recursos das listas; unificar NF-e e NFC-e.

## Riscos
Branch `feat/servicos-nota-simplificada` também mexe em `Layout.tsx`: conflito pequeno no merge. Testes e2e que navegam para `/emissoes` e `/notas-nfe` precisam ser ajustados.
