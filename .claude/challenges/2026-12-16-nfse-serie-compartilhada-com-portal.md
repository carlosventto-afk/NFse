# NFS-e: série compartilhada com o portal do governo

Data: 2026-12-16

## O que aconteceu

A empresa emitia pelo portal (Emissor Web, série 70000) e o sistema foi
configurado na mesma série. Uma DPS nossa foi recusada (E0008); na retentativa,
o worker consultou `GET /dps/{id}`, achou uma nota naquele número e a adotou,
sem ver que era do portal, com outro valor e outro cliente.

## O que aprendemos

- O `dps_id` é só município + CNPJ + série + número: prova que o número foi
  usado, não por quem.
- `GET /dps/{id}` na SEFIN Nacional devolve a chave sem o XML. Para conferir, é
  preciso `GET /nfse/{chave}`.
- Para saber a origem, olhar `verAplic` dentro de `infDPS`: `NFSeKit/1.0` é o
  sistema, `EmissorWeb_*` é o portal.
- O arquivo `NFSe_{serie}_{numero}.xml` baixado do sistema pode conter a nota
  do portal: conferir valor e cliente, não o nome do arquivo.

## Correção permanente

`app/conferencia_nfse.py` compara valor, cliente, competência e origem antes de
adotar. Divergência vira `NUMERO_JA_USADO`, sem nova tentativa automática.

## Cuidado

Linhas adotadas por engano antes da correção continuam "autorizada", com a
chave da nota do portal. Cancelar uma delas cancela a nota real do portal.
