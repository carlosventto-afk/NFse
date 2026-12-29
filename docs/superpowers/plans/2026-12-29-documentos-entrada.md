# Documentos de entrada (NF-e e CT-e) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Coletar NF-e e CT-e recebidos pela empresa, guardar o XML por X dias, mandar por e-mail a destinatários confirmados e apagar o XML Y dias depois do envio.

**Architecture:** Três filas novas no `loop_worker` (coleta + Ciência, envio, exclusão), no mesmo desenho do Monitor de NFS-e (`app/monitor_nfse.py`): cursor de NSU por empresa e tipo, reserva com `FOR UPDATE SKIP LOCKED`, erro gravado na linha. Cliente SOAP novo em `nfe_core/` para a Distribuição DF-e e para o evento de Ciência. Tela nova para o admin, ao lado da do NFstock.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2 async + Postgres, Alembic, httpx (`MockTransport` nos testes), lxml, aiosmtplib, React + TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-29-documentos-entrada-design.md`

## Global Constraints

- Coleta sempre em **produção** e só leitura; a Ciência é ato real em produção (spec, Restrições).
- Intervalo de consulta com cursor sem novidade ou rejeição 656: **1 hora**. Mesmo valor de `INTERVALO` em `app/monitor_nfse.py`.
- X (`entrada_dias_guarda`) e Y (`entrada_dias_pos_envio`): inteiros **0 a 365**, padrão **30** e **30**.
- Anexo: **15 MB** por e-mail (zip).
- Ciência reenviada **uma vez por dia por até 7 dias**; depois `situacao_xml = "sem_xml_completo"`.
- **Nunca** apagar XML sem `enviado_em` preenchido; destinatário só conta se `confirmado_em` não for nulo; sem nenhum confirmado, envio e exclusão ficam parados.
- `excluir_em` é gravado no envio com o Y vigente; mudar Y depois não altera o que já foi enviado.
- Exclusão apaga só `xml` (vira `NULL`) e preenche `excluido_em`; a linha fica.
- Resumo de NF-e cancelada (`cSitNFe = 3`) não recebe Ciência.
- XML em coluna binária (`LargeBinary`), como `NotaNacional.xml`.
- Só o admin da empresa (`exigir_admin_empresa`) usa a configuração; item de menu com `soAdmin: true`.
- Textos de tela e mensagens em português; commits em conventional commits com `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Testes: `DATABASE_URL_TEST` pode apontar para outro Postgres se o embarcado de `tests/` travar (ver memória do projeto); nunca rodar pytest em paralelo.
- Endereços SOAP, códigos de retorno (138, 137, 656, 135, 136, 573) e o evento 210210 vêm da especificação da SEFAZ e **não foram validados no repositório**: conferir na documentação oficial na Task 2 e Task 5 antes de fixar.

## Review Focus

1. Lote com documento ilegível ou schema desconhecido: grava e conta, não trava o NSU nem os seguintes (Task 4).
2. Rejeição 656 (consumo indevido) e 137 (sem documentos): espera 1 hora sem avançar nem repetir em laço (Task 4).
3. Ciência já registrada antes (573) ou duas filas pegando o mesmo resumo: trata como sucesso, sem duplicar (Task 5).
4. Envio parcial (SMTP aceita para uns destinatários e falha para outros): nada é marcado enviado, tenta de novo (Task 7).
5. Troca de Y depois do envio, Y = 0 e remoção do último destinatário confirmado: nunca apaga o que não foi enviado e nunca apaga em massa por mudança de configuração (Tasks 7, 8, 9).

---

### Task 1: Modelos e migration

**Files:**
- Modify: `app/models.py`
- Create: `alembic/versions/<novo_id>_documentos_entrada.py` (`down_revision` = head atual, ver `python -m alembic heads`)
- Test: `tests/test_documentos_entrada_modelos.py`

**Interfaces:**
- Produces (em `app/models.py`):
  - `Empresa.entrada_ativa: bool` (padrão `False`), `Empresa.entrada_dias_guarda: int` (padrão 30), `Empresa.entrada_dias_pos_envio: int` (padrão 30), todos `server_default`.
  - `class DistribuicaoDfe` (tabela `distribuicao_dfe`): `id`, `empresa_id`, `tipo` ("nfe"|"cte"), `cnpj`, `ultimo_nsu: int` (BigInteger, 0), `max_nsu: int`, `proxima_consulta_em`, `ultima_consulta_em`, `ultimo_erro`, `em_carga: bool`; único (`empresa_id`, `tipo`).
  - `class DocumentoEntrada` (tabela `documentos_entrada`): `id`, `empresa_id`, `tipo`, `chave_acesso` (String 44), `nsu` (BigInteger), `emitente_cnpj`, `emitente_nome`, `valor` (Numeric 14,2, nulo), `emitida_em` (DateTime nulo), `cancelada: bool`, `situacao_xml` ("resumo"|"completo"|"sem_xml_completo"), `xml: bytes | None`, `recebido_em`, `ciencia_status` (None|"registrada"|"erro"), `ciencia_tentativas: int`, `ciencia_proxima_em`, `ciencia_erro`, `enviado_em`, `excluir_em`, `excluido_em`, `envio_tentativas: int`, `envio_proxima_em`, `envio_erro`; único (`empresa_id`, `tipo`, `chave_acesso`).
  - `class DestinatarioEntrada` (tabela `destinatarios_entrada`): `id`, `empresa_id`, `email`, `token_confirmacao` (String 64, único), `confirmado_em`, `criado_em`; único (`empresa_id`, `email`).

- [ ] **Step 1: Write the failing test** `test_documento_entrada_unico_por_empresa_tipo_chave`: criar empresa com `criar_empresa_titular`, inserir dois `DocumentoEntrada` com mesma (empresa, tipo, chave) e esperar `IntegrityError` no `commit`. `test_padroes_da_empresa`: `empresa.entrada_ativa is False`, `entrada_dias_guarda == 30`, `entrada_dias_pos_envio == 30` após refresh.
- [ ] **Step 2: Run** `python -m pytest tests/test_documentos_entrada_modelos.py -q` — Expected: FAIL (import).
- [ ] **Step 3: Implement** os modelos acima e a migration (colunas em `empresas` com `server_default`, três tabelas novas, `downgrade` simétrico).
- [ ] **Step 4: Run** o teste novo e `tests/test_models_migration.py` — Expected: PASS (`alembic heads` com uma head só).
- [ ] **Step 5: Commit** `feat: modelos de documentos de entrada`.

### Task 2: Cliente da Distribuição DF-e

**Files:**
- Create: `nfe_core/distribuicao.py`
- Modify: `nfe_core/__init__.py` (exportar)
- Test: `tests/test_nfe_distribuicao.py`

**Interfaces:**
- Produces:
  - `@dataclass DocumentoDistribuido(nsu: int, schema: str, xml: bytes)` — `schema` é o prefixo do atributo `schema` do `docZip` (ex.: `"resNFe"`, `"procNFe"`, `"procEventoNFe"`, `"procCTe"`, `"procEventoCTe"`).
  - `@dataclass RespostaDistribuicao(c_stat: str, x_motivo: str, ult_nsu: int, max_nsu: int, documentos: list[DocumentoDistribuido])`.
  - `class DistribuicaoClient(tipo: Literal["nfe","cte"], pfx_base64: str | None = None, senha: str | None = None, transport: httpx.AsyncBaseTransport | None = None)` com `async distribuir(cnpj: str, uf_ibge: str, ult_nsu: int) -> RespostaDistribuicao`.
  - Reusa `_contexto_tls`, `_envelope`, `_ler_retorno` de `nfe_core/client.py`; levanta `SefazTransporteError` em falha de rede/HTTP.

- [ ] **Step 1: Write the failing tests** com `httpx.MockTransport`: `test_distribuir_envia_distNSU_com_cnpj_uf_e_ultnsu` (corpo contém `<distNSU><ultNSU>000000000000012</ultNSU></distNSU>`, `<CNPJ>`, `<cUFAutor>`; NF-e e CT-e usam endereços diferentes); `test_lê_doczip_gzip_base64_e_nsu` (resposta com dois `docZip`, `NSU="000000000000013"`, `schema="procNFe_v1.01.xsd"` → `DocumentoDistribuido(13, "procNFe", <xml>)`); `test_c_stat_137_sem_documentos`; `test_c_stat_656_devolve_resposta_sem_levantar`; `test_http_500_sem_fault_levanta_transporte_error`.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.** Endereços de produção do Ambiente Nacional (conferir na documentação oficial): NF-e `https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx`, CT-e `https://www1.cte.fazenda.gov.br/CTeDistribuicaoDFe/CTeDistribuicaoDFe.asmx`. Conferir ali o nome do serviço/operação SOAP e a versão (`1.01`) de cada um e fixá-los como constantes com comentário da fonte.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat: cliente da Distribuicao DF-e (NF-e e CT-e)`.

### Task 3: Leitura dos documentos recebidos

**Files:**
- Create: `app/leitura_entrada.py`
- Test: `tests/test_leitura_entrada.py` (XMLs mínimos em `tests/` como constantes)

**Interfaces:**
- Produces: `@dataclass DadosEntrada(tipo: str, chave: str, emitente_cnpj: str | None, emitente_nome: str | None, valor: Decimal | None, emitida_em: datetime | None, cancelada: bool, completo: bool)` e `ler_documento(schema: str, xml: bytes) -> DadosEntrada | None` — `None` para eventos (`procEvento*`, `resEvento`), que `ler_evento(schema, xml) -> tuple[str, str] | None` devolve como `(chave, tipo_evento)` (ex.: `("3519…", "110111")`).
- Regras: `resNFe` → `completo=False`, `cancelada = (cSitNFe == "3")`; `procNFe` → `completo=True`, valor de `vNF`; `procCTe` → `completo=True`, valor de `vTPrest`; chave de `chNFe`/`protCTe`/`Id` sem o prefixo `NFe`/`CTe`.

- [ ] **Step 1: Write the failing tests:** `test_res_nfe_resumo_nao_completo`, `test_res_nfe_cancelada_csitnfe_3`, `test_proc_nfe_completo_com_valor_e_emitente`, `test_proc_cte_completo_valor_prestacao`, `test_evento_cancelamento_devolve_chave_e_tipo_110111`, `test_xml_quebrado_levanta_ValueError`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** com `lxml` e `XMLParser(resolve_entities=False, no_network=True)` (padrão de `app/monitor_nfse.py`). **Step 4: Run** — PASS. **Step 5: Commit** `feat: leitura dos documentos de entrada`.

### Task 4: Fila de coleta

**Files:**
- Create: `app/entrada_coleta.py`
- Test: `tests/test_entrada_coleta.py`

**Interfaces:**
- Consumes: `DistribuicaoClient`, `ler_documento`, `ler_evento`, modelos da Task 1.
- Produces: `async consultar_um_cursor(session: AsyncSession, settings: Settings | None = None, transport=None) -> bool` — `False` se nenhum cursor vencido. Cursores são criados sob demanda para empresas com `entrada_ativa` (um por tipo), como `_reservar` em `app/monitor_nfse.py`.

- [ ] **Step 1: Write the failing tests** (com `MockTransport` devolvendo respostas montadas e `db_session`):
  - `test_grava_proc_nfe_e_avanca_nsu`
  - `test_resumo_vira_documento_resumo_e_proc_posterior_completa_o_mesmo_registro` (mesma chave: atualiza `xml`, `situacao_xml="completo"`, não duplica)
  - `test_evento_de_cancelamento_marca_cancelada_na_chave`
  - `test_137_espera_uma_hora_sem_novos_documentos`
  - `test_656_espera_uma_hora_e_grava_erro`
  - `test_documento_ilegivel_e_guardado_e_o_lote_segue` (Review Focus 1)
  - `test_certificado_vencido_registra_erro_e_nao_consulta`
  - `test_empresa_sem_entrada_ativa_nao_gera_cursor`
  - `test_lote_com_mais_documentos_continua_ate_ult_nsu_igual_max_nsu`
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** espelhando `consultar_uma_empresa` do Monitor (reserva, `em_carga`, `_encerrar_com_erro`); avançar `ultimo_nsu` só após gravar o lote; `recebido_em` = momento da gravação do XML completo. **Step 4: Run** — PASS. **Step 5: Commit** `feat: fila de coleta de NF-e e CT-e de entrada`.

### Task 5: Ciência da Operação

**Files:**
- Create: `nfe_core/ciencia.py`, `app/entrada_ciencia.py`
- Modify: `nfe_core/__init__.py`
- Test: `tests/test_nfe_ciencia.py`, `tests/test_entrada_ciencia.py`

**Interfaces:**
- Produces:
  - `build_evento_ciencia_xml(chave: str, cnpj: str, tp_amb: int, dh_evento: datetime) -> bytes` (evento 210210, `cOrgao` 91, `nSeqEvento` 1; assinar com `sign_evento_nfe` e envelopar com `envelopar_evento`).
  - `@dataclass RespostaCiencia(registrada: bool, c_stat: str, x_motivo: str)` e `async registrar_ciencia(pfx_base64: str, senha: str | None, chave: str, cnpj: str, transport=None) -> RespostaCiencia` — `registrada=True` para 135, 136 e 573 (duplicidade; confirmar os códigos na documentação).
  - `async registrar_ciencias_pendentes(session: AsyncSession, settings: Settings | None = None, transport=None) -> bool`: pega um `DocumentoEntrada` NF-e com `situacao_xml="resumo"`, `cancelada=False`, empresa com `entrada_ativa`, `ciencia_status` nulo ou `"erro"` e `ciencia_proxima_em` vencida.

- [ ] **Step 1: Write the failing tests:** `test_evento_ciencia_tem_tpevento_210210_e_id_ID210210_chave_01`; `test_registrar_ciencia_135_e_sucesso`; `test_registrar_ciencia_573_duplicidade_conta_como_sucesso` (Review Focus 3); `test_ciencia_marca_registrada_e_nao_repete`; `test_falha_reagenda_para_24h_e_incrementa_tentativas`; `test_apos_7_tentativas_vira_sem_xml_completo`; `test_resumo_cancelado_nao_recebe_ciencia`; `test_empresa_sem_entrada_ativa_nao_recebe_ciencia`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** Endereço do evento no Ambiente Nacional (conferir): `https://www.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx`. Reusar o fluxo de `SefazClient.registrar_evento` com URL explícita. **Step 4: Run** — PASS. **Step 5: Commit** `feat: ciencia da operacao automatica para NF-e de entrada`.

### Task 6: E-mail com anexo e destinatários confirmados

**Files:**
- Modify: `app/email.py`
- Create: `app/routers/documentos_entrada.py` (só as rotas de destinatário nesta task; as demais na Task 9), `app/schemas.py` (adicionar)
- Modify: `app/main.py`
- Test: `tests/test_email_entrada.py`, `tests/test_destinatarios_entrada.py`

**Interfaces:**
- Produces:
  - `async enviar_zip_entrada(destinatarios: list[str], assunto: str, corpo: str, nome_zip: str, conteudo_zip: bytes) -> None` (levanta a exceção do `aiosmtplib` em falha; uma única mensagem com todos em `To`).
  - `async enviar_confirmacao_destinatario(destinatario: str, link: str) -> None`.
  - Rotas (admin): `GET /api/documentos-entrada/destinatarios` → lista `{id, email, confirmado: bool}`; `POST /api/documentos-entrada/destinatarios` `{email}` → cria com `token_confirmacao = secrets.token_urlsafe(32)` e envia o link `{app_base_url}/confirmar-destinatario?token=…`; `DELETE /api/documentos-entrada/destinatarios/{id}`; rota pública `POST /api/documentos-entrada/destinatarios/confirmar` `{token}` → preenche `confirmado_em`.

- [ ] **Step 1: Write the failing tests** (substituir `aiosmtplib.send` por `monkeypatch`): `test_enviar_zip_anexa_o_arquivo_com_nome_e_destinatarios`; `test_post_destinatario_cria_nao_confirmado_e_envia_link`; `test_email_duplicado_na_empresa_422`; `test_confirmar_com_token_valido_marca_confirmado`; `test_confirmar_token_invalido_404`; `test_operador_nao_cria_destinatario_403`; `test_remover_ultimo_confirmado_com_entrada_ativa_422` (Review Focus 5: a empresa ativa precisa de ao menos um confirmado).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS. **Step 5: Commit** `feat: destinatarios confirmados e e-mail com anexo para documentos de entrada`.

### Task 7: Fila de envio por e-mail

**Files:**
- Create: `app/entrada_retencao.py`
- Test: `tests/test_entrada_envio.py`

**Interfaces:**
- Consumes: `enviar_zip_entrada` (Task 6), modelos da Task 1.
- Produces: `async enviar_vencidos_da_empresa(session: AsyncSession, empresa: Empresa, agora: datetime | None = None) -> bool` e `async processar_envio_entrada(session: AsyncSession) -> bool` (uma empresa com documentos vencidos por chamada; `False` se não há).
- Elegível: `situacao_xml="completo"`, `xml` não nulo, `enviado_em` nulo, `recebido_em + entrada_dias_guarda dias <= agora`, `envio_proxima_em` nula ou vencida. Empresa precisa de `entrada_ativa` e ao menos um destinatário confirmado.
- Agrupa em zips de até 15 MB (soma dos XMLs sem compressão como limite conservador); nomes `{tipo}-{chave}.xml` dentro do zip; um e-mail por zip. No sucesso do lote: `enviado_em = agora`, `excluir_em = agora + entrada_dias_pos_envio dias`, `envio_erro = None`. Falha: `envio_tentativas += 1`, `envio_erro`, `envio_proxima_em` com backoff (1 min, 5 min, 30 min, 2 h, 6 h) e nenhum documento do lote marcado enviado.

- [ ] **Step 1: Write the failing tests:** `test_envia_somente_documentos_com_prazo_x_vencido`; `test_marca_enviado_e_grava_excluir_em_com_y_vigente`; `test_mudar_y_depois_nao_altera_excluir_em_ja_gravado` (Review Focus 5); `test_sem_destinatario_confirmado_nao_envia_nada`; `test_falha_do_smtp_nao_marca_enviado_e_agenda_nova_tentativa` (Review Focus 4); `test_lote_acima_de_15mb_divide_em_dois_emails`; `test_empresa_sem_entrada_ativa_nao_envia`; `test_resumo_e_sem_xml_completo_nunca_sao_enviados`; `test_x_igual_a_zero_envia_no_mesmo_dia`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS. **Step 5: Commit** `feat: envio por e-mail dos documentos de entrada vencidos`.

### Task 8: Fila de exclusão

**Files:**
- Modify: `app/entrada_retencao.py`
- Test: `tests/test_entrada_exclusao.py`

**Interfaces:**
- Produces: `async excluir_vencidos(session: AsyncSession, agora: datetime | None = None) -> bool`: documentos com `enviado_em` não nulo, `excluir_em <= agora`, `xml` não nulo → `xml = None`, `excluido_em = agora`. Devolve `False` se nada a apagar.

- [ ] **Step 1: Write the failing tests:** `test_apaga_xml_e_mantem_a_linha_de_historico`; `test_nao_apaga_documento_nao_enviado_mesmo_com_prazo_vencido` (anti-objetivo); `test_nao_apaga_antes_de_excluir_em`; `test_y_zero_apaga_logo_apos_o_envio`; `test_documento_ja_excluido_nao_e_processado_de_novo`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** (um `UPDATE` com as três condições, em lote). **Step 4: Run** — PASS. **Step 5: Commit** `feat: exclusao do XML apos o prazo pos-envio`.

### Task 9: API de configuração, listagem e reenvio

**Files:**
- Modify: `app/routers/documentos_entrada.py`, `app/schemas.py`, `tests/test_main_rotas_registradas.py`
- Test: `tests/test_documentos_entrada_api.py`

**Interfaces:**
- Produces (admin; prefixo `/api/documentos-entrada`):
  - `GET /config` / `PUT /config` `{ativa: bool, dias_guarda: int, dias_pos_envio: int}` — valida 0..365; **ativar exige ≥ 1 destinatário confirmado**, senão 422; ao ativar, os cursores nascem na próxima volta da fila.
  - `GET /resumo` → `{coletados, aguardando_prazo, enviados, excluidos, com_erro, sem_xml_completo}` (contadores por empresa).
  - `GET /` → lista paginada (`?tipo=nfe|cte&situacao=…&pagina=…`) sem o XML: chave, tipo, emitente, valor, `emitida_em`, situação, `enviado_em`, `excluido_em`, `envio_erro`, `ciencia_erro`.
  - `POST /{id}/reenviar`: zera `envio_*` e `enviado_em` de documento **não excluído** e ainda com XML; 409 se já excluído.
- Adicionar as rotas novas em `tests/test_main_rotas_registradas.py`.

- [ ] **Step 1: Write the failing tests:** `test_ativar_sem_destinatario_confirmado_422`; `test_ativar_com_confirmado_200`; `test_dias_fora_de_0_365_422`; `test_resumo_conta_por_situacao`; `test_listagem_filtra_por_tipo_e_nao_devolve_xml`; `test_reenviar_excluido_409`; `test_reenviar_volta_o_documento_para_a_fila`; `test_operador_recebe_403_em_todas`; `test_empresa_so_ve_os_proprios_documentos`.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** com `tests/test_main_rotas_registradas.py` — PASS. **Step 5: Commit** `feat: API de configuracao e acompanhamento dos documentos de entrada`.

### Task 10: Ligar as filas ao worker

**Files:**
- Modify: `app/worker.py` (`_loop_filas`)
- Test: `tests/test_worker_entrada.py`

**Interfaces:**
- Consumes: `consultar_um_cursor`, `registrar_ciencias_pendentes`, `processar_envio_entrada`, `excluir_vencidos`. Cada uma entra em `_passo(...)` como as demais; o resultado entra no `any([...])`. O envio roda no máximo uma vez por dia por empresa (a fila só acha documentos vencidos; um marcador simples por empresa não é necessário, pois o envio é idempotente por `enviado_em`).

- [ ] **Step 1: Write the failing test** `test_loop_filas_chama_as_quatro_filas_de_entrada` (substituir as funções por `monkeypatch`, como os testes de `tests/test_worker*.py`, e verificar que cada uma foi chamada numa volta; a volta termina por exceção de parada, padrão dos testes existentes).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** `tests -k worker` — PASS. **Step 5: Commit** `feat: filas de documentos de entrada no worker`.

### Task 11: Tela no frontend

**Files:**
- Create: `frontend/src/api/documentosEntrada.ts`, `frontend/src/pages/DocumentosEntradaPage.tsx`, `frontend/src/pages/ConfirmarDestinatarioPage.tsx`
- Modify: `frontend/src/App.tsx`, `frontend/src/components/Layout.tsx`

**Interfaces:**
- Consumes: as rotas da Task 6 e da Task 9.
- Produces: rota `/documentos-entrada` (menu "Notas de entrada", `soAdmin: true`, ícone do `lucide-react`) e rota pública `/confirmar-destinatario?token=` (fora de `RotaProtegida`, que chama o `POST …/confirmar`).
- A tela mostra: configuração (ativar, X, Y, aviso quando Y = 0: "apaga logo após o envio e não deixa margem para erro"), lista de destinatários com estado "confirmado/aguardando confirmação" e remoção, contadores no padrão `.tiles`, tabela de documentos com filtros de tipo e situação, coluna de erro e botão "Reenviar". Padrão visual e de chamadas: `frontend/src/pages/NfstockPage.tsx` e `frontend/src/api/nfstock.ts`.

- [ ] **Step 1:** criar a API tipada e as duas páginas; registrar rotas e item de menu.
- [ ] **Step 2: Run** `cd frontend && npx tsc -b && npm run build` — Expected: sem erros.
- [ ] **Step 3: Verificar no navegador** com build + preview (`npm run preview`, nunca o dev server), logado como admin e como operador: o admin vê o item e a tela; o operador não vê o item.
- [ ] **Step 4: Commit** `feat(frontend): tela de notas de entrada e confirmacao de destinatario`.

### Task 12: Verificação final e registro

**Files:**
- Modify: `docs/superpowers/specs/2026-12-29-documentos-entrada-design.md` (estado → implementado), memória do projeto (`project_notafiscal_entrada.md` + linha no `MEMORY.md`)

- [ ] **Step 1: Run** a suíte completa em um único processo (`python -m pytest tests -q`) — Expected: tudo verde, uma só head do Alembic.
- [ ] **Step 2:** conferir o checklist do spec: cada item de **Objetivos** e cada **Chamada da revisão** tem um teste nomeado acima.
- [ ] **Step 3:** registrar no PR/resumo o que **não** foi validado em produção: Distribuição DF-e, Ciência (ato real; testar numa empresa de teste) e o primeiro envio por e-mail.
- [ ] **Step 4: Commit** `docs: documentos de entrada implementados`.
