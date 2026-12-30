# NF-e e CT-e de entrada: coleta, guarda por prazo, envio por e-mail e exclusão

Data: 2026-12-29. Estado: aprovado e implementado na branch `feat/documentos-entrada` (2026-12-30), ainda sem deploy e sem teste contra a SEFAZ real.

## Intenção e por quê

A empresa recebe NF-e (como destinatária) e CT-e (como tomadora do frete). Quer que o sistema baixe esses XMLs sozinho, guarde por um prazo definido por ela, mande por e-mail a quem vai guardá-los em definitivo (contador, a própria empresa, outros) e só então os apague do sistema. O sistema é um **depósito temporário**, não o arquivo fiscal: a guarda legal de 5 anos fica com quem recebe o e-mail.

Hoje o Monitor de NFS-e (`app/monitor_nfse.py`) já faz algo parecido para NFS-e, mas só coleta e confere. NF-e e CT-e de entrada não existem no sistema.

## Objetivos

- Coletar por CNPJ, sem ação do usuário, as NF-e e os CT-e emitidos contra a empresa, com o XML completo.
- Registrar automaticamente a Ciência da Operação em toda NF-e recebida (decisão do usuário), porque sem ela a SEFAZ só entrega o resumo.
- Prazos definidos pelo usuário, por empresa: **X dias** de guarda antes do envio e **Y dias** depois do envio antes da exclusão.
- Enviar por e-mail a uma lista de destinatários configurável por empresa, em lotes com os XMLs em anexo.
- Excluir o XML só depois de o envio ter sido aceito pelo servidor de e-mail e de passados os Y dias.
- Mostrar em uma tela o que foi coletado, o que está esperando, o que foi enviado, o que foi excluído e os erros.

## Não objetivos

- Notas anteriores à data de ativação além do que a SEFAZ devolver na primeira consulta (ela entrega só uma janela recente).
- Qualquer manifestação além da Ciência (Confirmação, Desconhecimento, Operação não Realizada).
- Escrituração, importação para ERP, conferência com o que a empresa pagou, integração com o NFstock.
- NFS-e (o Monitor atual continua como está) e as notas emitidas pela própria empresa.
- CT-e OS, MDF-e, NFC-e de entrada.
- Um e-mail por nota.

## Anti-objetivo

**Apagar um XML que não chegou por e-mail.** Se o envio falha, não há destinatário configurado ou o certificado/coleta está com erro, nada é excluído. Na dúvida, o XML fica.

## Restrições

- Certificado A1 por empresa já existe (`Empresa.certificado_pfx_cifrado`) e precisa ser do mesmo CNPJ.
- A consulta usa o CNPJ e a UF da empresa (`Empresa.uf`, `Empresa.cnpj`).
- A SEFAZ limita a frequência: sem documento novo, a consulta deve esperar cerca de uma hora (rejeição por "consumo indevido"). O Monitor de NFS-e já respeita um intervalo de uma hora; manter o mesmo.
- Como o Monitor, a coleta usa sempre o ambiente de **produção** (nota recebida de verdade só existe lá) e só lê. **A Ciência é um ato oficial e real em produção**; o primeiro teste deve usar uma empresa de teste.
- SMTP existente (`app/email.py`, aiosmtplib) sem anexos hoje; precisa de uma função nova com anexo. Limite de anexo tratado como 15 MB por e-mail.
- Os endereços SOAP, os códigos de resposta (138 com documentos, 137 sem, 656 consumo indevido) e o código do evento de Ciência (210210) são da especificação da SEFAZ e **não foram validados neste repositório**. Quem construir deve conferi-los na documentação oficial antes de depender deles.

## Abordagens consideradas

1. **Pipeline próprio no worker, no desenho do Monitor de NFS-e. (escolhida pelo usuário)** Consulta direta à Distribuição DF-e da SEFAZ com o certificado da empresa; tabelas e filas novas; sem custo de terceiro; cobre NF-e e CT-e. Custo: implementar o SOAP e o controle de NSU.
2. Buscar via NFstock ou outro serviço de terceiros. Descartada: a consulta do NFstock não lista CT-e e depende de assinatura externa.

## Desenho

### Dados

- **Cursor por empresa e tipo** (NF-e, CT-e): último NSU lido, maior NSU conhecido, próxima consulta, último erro. Mesmo papel de `MonitorNfse`.
- **Documento de entrada**: empresa, tipo (nfe/cte), chave de acesso (44 dígitos, única por empresa), NSU, dados de listagem (emitente, valor, data de emissão), situação do documento (resumo, completo, cancelado), XML (bytes, nulo quando excluído), `recebido_em`, controle de ciência (NF-e), controle de envio (`enviado_em`, tentativas, erro) e `excluido_em`.
- **Configuração por empresa**: ativa/desativa, dias de guarda X, dias após o envio Y, lista de e-mails. Só o admin da empresa edita.

### Fluxo

1. **Coleta** (fila no `loop_worker`, de hora em hora por empresa e tipo): lê o lote a partir do último NSU, grava cada documento, avança o NSU só depois de gravar. Resumo de NF-e entra como "resumo".
2. **Ciência** (NF-e): para cada resumo de nota não cancelada, envia o evento de Ciência assinado com o certificado da empresa. Registrado o evento, a SEFAZ passa a entregar o XML completo em um NSU posterior, e o documento vira "completo". Resumo de nota cancelada não recebe Ciência.
3. **Envio**: uma vez por dia, para cada empresa com destinatários, junta os documentos completos cujo prazo X venceu (`recebido_em` + X dias) e ainda não foram enviados, agrupa em zips de até 15 MB e manda um e-mail por zip a todos os destinatários. Só depois de o SMTP aceitar a mensagem marca `enviado_em`.
4. **Exclusão**: documentos com `enviado_em` + Y dias vencido têm o XML apagado. A linha (chave, emitente, valor, datas, `excluido_em`) permanece, para a tela de histórico e para não reimportar o mesmo documento.

### Tela

Página nova para o admin da empresa, ao lado do NFstock no menu: configuração (ativar, X, Y, e-mails), contadores (coletados, esperando prazo, enviados, excluídos, com erro) e lista de documentos filtrável por tipo e situação, com o erro de cada um.

### Chamadas a decidir antes de construir já assumidas pelo desenho (minhas)

- Prazos contados em dias corridos a partir de `recebido_em`. Alterar X vale para o que ainda não foi enviado (calculado na hora da fila). O prazo de exclusão (`excluir_em`) é **gravado no momento do envio** com o Y vigente; alterar Y depois só vale para envios futuros, e nunca apaga em massa o que já foi enviado.
- Y igual a zero apaga o XML logo após o envio.
- Excluir apaga só o XML; a linha de histórico fica.
- Sem nenhum destinatário válido, o envio e a exclusão ficam parados e a tela avisa.
- Falha de envio repete com intervalo crescente; passar de algumas tentativas deixa o documento em erro visível, ainda sem excluir.
- "Entregue" aqui significa "aceito pelo servidor SMTP". Não há leitura de devolução (bounce).

### Proteções contra e-mail que não chega (decisão do usuário)

O usuário aceitou o risco de "aceito pelo SMTP" como prova de envio, **sem confirmação manual antes de apagar**, com estas proteções:

- O prazo Y é o colchão: o XML só é apagado Y dias depois do envio (padrão 30). A tela avisa que Y = 0 apaga logo após o envio e não deixa margem.
- Ao cadastrar um destinatário, o sistema envia um e-mail de teste com um link de confirmação. Destinatário não confirmado não conta como válido: sem ao menos um confirmado, o envio e a exclusão ficam parados.
- Botão de reenvio manual, na tela, para qualquer documento ainda não excluído.

## Chamadas da revisão (minhas, para o usuário conferir)

- **Padrões e limites:** X e Y são obrigatórios, inteiros de 0 a 365; ao ativar a empresa vêm preenchidos com X = 30 e Y = 30 e o usuário pode alterar. Ativar exige ao menos um e-mail válido.
- **Resumo que nunca vira completo:** a Ciência é reenviada uma vez por dia por até 7 dias; depois disso o documento fica "sem XML completo" com alerta na tela. Nunca é enviado nem excluído por e-mail, porque não há XML a apagar.
- **NF-e e CT-e saem juntos** na primeira versão; a Distribuição DF-e é nacional, então não depende da UF da empresa (a UF entra só como parâmetro da consulta).
- **Segurança da Ciência:** só dispara para empresas em que o admin ativou o recurso; o primeiro teste deve ser em uma empresa de teste.
- **Armazenamento:** XML em coluna binária no Postgres, como `NotaNacional.xml` já faz hoje; o volume é limitado pelo prazo X+Y.
- **Filiais:** cada empresa do sistema tem o CNPJ completo e a regra "mesmo CNPJ" do Monitor vale; certificado de outra raiz aparece como erro na tela.

## Deixado ao construtor

Nomes de tabelas e colunas, horários da coleta e do envio diário, intervalos de repetição, nome dos arquivos e organização dentro do zip, texto do e-mail, tratamento dos eventos de cancelamento do emitente sobre uma nota já coletada, layout da tela dentro do padrão existente.
