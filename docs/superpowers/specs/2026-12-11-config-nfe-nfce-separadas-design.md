# Configurações separadas de NF-e e NFC-e

## Por quê

NF-e (modelo 55) e NFC-e (modelo 65) seguem caminhos diferentes: servidores
diferentes na SEFAZ, numeração própria, CSC e QR Code só na NFC-e, e a
empresa pode estar em produção numa e testando a outra (ex.: a W. C. de
Souza vai testar a NFC-e em homologação). Hoje o **ambiente** é um campo só
da empresa (`empresas.ambiente`), que vale para NFS-e, NF-e e NFC-e ao
mesmo tempo, e a tela mistura a numeração da NFC-e dentro da seção da NF-e.

## Objetivos

- Ambiente próprio para NF-e e para NFC-e (o campo atual continua sendo o
  da NFS-e).
- Seções separadas em Configurações: **NFS-e**, **NF-e** e **NFC-e**, cada
  uma com ambiente, série e próximo número; a NFC-e também com o CSC.
- Teste de conexão com a SEFAZ por modelo (servidor da NF-e e da NFC-e
  são diferentes).

## Não objetivos

- Certificado separado por modelo (o A1 é do CNPJ, um só).
- Mudar dados do emitente: IE, regime (CRT), UF e crédito do Simples são do
  CNPJ e valem para os dois modelos; ficam numa seção comum.

## Abordagens

| Abordagem | Prós | Contras |
|---|---|---|
| **A. Colunas `ambiente_nfe` e `ambiente_nfce` na empresa (escolhida)** | Simples; segue o padrão de `serie_nfe`/`serie_nfce` que já existe | Mais duas colunas na `empresas` |
| B. Tabela de configuração por modelo | Escala para outros documentos | Reestrutura numeração e CSC já existentes, mais migração e mais risco agora |

## Desenho

- **Banco:** `empresas.ambiente_nfe` e `empresas.ambiente_nfce`
  (varchar 20, NOT NULL). A migração preenche as duas com o valor atual de
  `empresas.ambiente`, para nada mudar de comportamento no deploy.
- **Emissão:** na primeira montagem de cada nota, o worker usa
  `ambiente_nfce` se `modelo == 65`, senão `ambiente_nfe` (hoje usa
  `empresa.ambiente`). Depois disso vale o ambiente gravado na própria nota,
  como já é hoje. `montar_nfe_data` usa o mesmo critério quando não recebe
  ambiente.
- **API:** `PUT /empresas/mim` aceita `ambiente_nfe` e `ambiente_nfce`
  (opcionais; não enviados = mantém) e `GET` devolve os dois.
  `GET /emissoes-nfe/sefaz/status?modelo=55|65` testa o servidor e o
  ambiente daquele modelo (padrão 55).
- **Tela de Configurações:**
  - "Emitente da NF-e e NFC-e": IE, regime, UF, crédito do Simples.
  - "NF-e": ambiente, série, próximo número, Testar conexão.
  - "NFC-e": ambiente, série, próximo número, ID e código do CSC, Testar
    conexão.
  - "NFS-e": o ambiente atual passa a se chamar ambiente da NFS-e; texto
    "vale para NFS-e e NF-e" sai.
- **Telas de emissão:** Emitir NF-e e Emitir NFC-e mostram um selo com o
  ambiente daquele modelo ("Homologação — sem valor fiscal" em destaque),
  para ninguém emitir no ambiente errado.
- **Selo do topo:** hoje mostra `empresa.ambiente`. Passa a mostrar o
  ambiente quando todos os documentos que a empresa usa estão no mesmo; se
  houver mistura, mostra "Ambientes mistos" com o detalhe por documento ao
  passar o mouse.

## Chamadas minhas (corrigíveis)

- O campo `ambiente` existente vira o da NFS-e (nada muda para quem só
  emite NFS-e).
- A migração copia o ambiente atual para NF-e e NFC-e.
- Selo do topo com "Ambientes mistos" quando diferem.
