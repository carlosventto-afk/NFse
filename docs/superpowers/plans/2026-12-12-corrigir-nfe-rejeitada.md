# Corrigir NF-e/NFC-e rejeitada — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** corrigir e reenviar NF-e/NFC-e rejeitada mantendo o número; NFC-e com dhEmi do envio.
**Spec:** docs/superpowers/specs/2026-12-12-corrigir-nfe-rejeitada-design.md

## Global Constraints
- Só `rejeitada` sem `protocolo_autorizacao` pode ser corrigida/reenviada (409 caso contrário, detalhe em português).
- Corrigir não pode trocar o modelo (422).
- Testes e2e via `npx playwright test` (build + preview).

## Review Focus
1. Corrigir com produto de outra empresa / inativo → mesmos 404/422 da criação (helper compartilhado).
2. Promotor de reemissão automática correndo junto do PUT → FOR UPDATE serializa.
3. NFC-e reenviada em outro mês → chave nova gravada, sem CHAVE_DIVERGENTE; NF-e continua bloqueando.
4. Nota denegada (rejeitada com protocolo) não oferece Corrigir/Reenviar.
5. Erros que não são JSON (texto livre antigo) continuam aparecendo.

### Task 1: API corrigir/reenviar
Files: `app/routers/emissoes_nfe.py`, `tests/test_emissoes_nfe_corrigir.py`, `tests/test_main_rotas_registradas.py`.
- [ ] RED: testes `test_corrigir_rejeitada_troca_itens_e_volta_para_pendente`, `test_corrigir_mantem_serie_numero_e_chave`, `test_corrigir_autorizada_devolve_409`, `test_corrigir_denegada_devolve_409`, `test_corrigir_nao_troca_modelo`, `test_corrigir_produto_de_outra_empresa_404`, `test_reenviar_rejeitada_volta_para_pendente_e_zera_agendamento`, `test_obter_emissao_de_outra_empresa_404`.
- [ ] GREEN: extrair `_resolver_itens(session, empresa_id, itens) -> list[dict]`; endpoints GET/PUT/POST reenviar.
- [ ] commit `feat: corrigir e reenviar nf-e rejeitada`.

### Task 2: dhEmi da NFC-e no envio
Files: `app/worker.py`, `tests/test_worker_nfe.py`.
- [ ] RED: `test_nfce_usa_o_momento_do_envio_no_dh_emi`, `test_nfce_reenviada_em_outro_mes_grava_chave_nova`; existente `test_retentativa_com_chave_recalculada_divergente_nao_reenvia` segue para modelo 55.
- [ ] GREEN: `_montar_e_assinar_nfe` usa `datetime.now(timezone.utc)` para modelo 65; divergência de chave só bloqueia modelo 55.
- [ ] commit `fix: nfc-e usa a hora do envio para nao cair na rejeicao 704`.

### Task 3: Telas
Files: `frontend/src/lib/erros.ts`, `NotasNfePage.tsx`, `EmissoesPage.tsx`, `EmissaoNfePage.tsx`, `api/emissoesNfe.ts`, `e2e/visual.spec.ts`, `e2e/fixtures.ts`.
- [ ] RED e2e: `motivo da rejeicao aparece legivel`, `corrigir nota rejeitada abre preenchida e envia PUT`, `reenviar agora chama a api`, `nota denegada nao oferece corrigir`.
- [ ] GREEN: `textoErros(erros: string | null): string`; ações no MenuAcoes; modo `?nota=` na EmissaoNfePage (sem rascunho, título "Corrigir NFC-e 1/1", botão "Reenviar NFC-e").
- [ ] commit `feat: telas para corrigir e reenviar nf-e rejeitada`.
