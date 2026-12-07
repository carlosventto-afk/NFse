# NF-e: comunicação real com a SEFAZ, campos faltantes e cancelamento

Data: 2026-12-07. Continua `2026-11-05-nfe-modelo-55-plan.md`, cuja "Fase 1 —
spike de homologação" nunca foi feita: o código da NF-e existia, mas nunca
falou com uma SEFAZ real.

## Pedido do usuário

1. Pesquisar os servidores ativos em nfe.fazenda.gov.br e configurar.
2. Usar o certificado de teste enviado pelo usuário (pendente de recebimento).
3. Implementar as telas para os campos faltantes.
4. Implementar o cancelamento.

## Fatos levantados

- Relação oficial de web services (produção e homologação), capturada em
  `docs/referencias/nfe-webservices-2026-12-07.md`. O Pará não tem servidor
  próprio: usa o **SVRS** (assim como AC, AL, AP, CE, DF, ES, PB, PI, RJ, RN, RO,
  RR, SC, SE, TO); MA usa o **SVAN**; AM, BA, GO, MG, MS, MT, PE, PR, RS e SP têm
  servidor próprio.
- Os servidores exigem mTLS com o A1 do emitente (HTTP 403 sem certificado de
  cliente) e apresentam cadeia ICP-Brasil (Raiz v10 + AC SERPRO SSLv1), que o
  `certifi` não contém. O SVAN usa outra cadeia: o bundle precisa conter
  `certifi` + as raízes ICP-Brasil (v5, v10, v11, v12, baixadas de
  acraiz.icpbrasil.gov.br).
- Schema oficial vigente: pacote PL_010i v1.02 (publicado em 06/12/2026, NT
  2025.002 v1.60). O XML que o sistema gerava não passaria nem na validação de
  schema: faltavam `cMunFG`, `indPres`, `xNome` e `enderEmit` do emitente,
  `enderDest`, `cEAN`/`cEANTrib`/`uTrib`/`qTrib`/`vUnTrib`/`indTot` no item,
  `modBC`/`pICMS` no ICMS, PIS, COFINS, `total/ICMSTot`, `transp` e `pag`.

## Decisões

- **Transporte: SOAP 1.2 montado à mão sobre `httpx`** (mesmo cliente HTTP e
  mesmo mTLS já usados na NFS-e), em vez do `zeep` previsto no spec. O `zeep`
  baixa o WSDL a cada chamada (mais uma conexão mTLS sujeita a falha), e o
  corpo `nfeDadosMsg` é um `any` XML que ele não tipa. Com `httpx` o envelope e
  a leitura da resposta (lxml) ficam explícitos e testáveis com
  `httpx.MockTransport`.
- **Validação local pelo XSD oficial antes de enviar.** Erro de schema vira
  rejeição clara na própria linha (`SCHEMA_XML`, com o campo), sem gastar uma
  chamada à SEFAZ; os testes validam o XML montado contra o mesmo XSD.
- **Autorização síncrona** (`indSinc=1`, uma NF-e por lote), como já previa o
  spec.
- **Cancelamento no worker**, no mesmo padrão da NFS-e: a rota só grava o
  pedido (`cancelamento_pendente`); o worker monta, assina e envia o evento
  110111 e guarda o `procEventoNFe`.
- **Responsável técnico (`infRespTec`)** vem de variáveis de ambiente: é a
  empresa que desenvolve o sistema, não a cliente.

## Fora de escopo (continua)

DANFE oficial (hoje é uma representação simplificada), contingência
SVC-AN/SVC-RS, inutilização, CC-e, ICMS-ST, grupos IBS/CBS (opcionais no
schema vigente; validar a exigência em homologação).
