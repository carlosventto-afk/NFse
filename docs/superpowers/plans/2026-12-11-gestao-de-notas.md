# Gestão de notas Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Uma tela `/notas` ("Gestão de notas") com abas NFS-e, NF-e e NFC-e, substituindo Emissões e Notas NF-e; e o topo mostrando o e-mail do usuário.

**Architecture:** Página casca `GestaoNotasPage` lê `?documento=`, decide as abas disponíveis por `/empresas/ativa` e renderiza `EmissoesPage` (NFS-e) ou `NotasNfePage modelo={55|65}`, passando a barra de abas de documento como prop para cada uma desenhar abaixo do cabeçalho. Rotas antigas viram redirecionamentos.

**Tech Stack:** React 18 + react-router, Playwright (build + preview, API mockada), FastAPI/pytest.

**Spec:** docs/superpowers/specs/2026-12-11-gestao-de-notas-design.md

## Global Constraints
- Título da tela: "Gestão de notas"; rótulos das abas: "NFS-e", "NF-e", "NFC-e"; parâmetro `documento` = `nfse` | `nfe` | `nfce`.
- Aba disponível: NFS-e se `emite_nfse`, NF-e se `emite_nfe`, NFC-e se `emite_nfce`. Uma só disponível → sem barra de documento.
- Sem `documento` ou valor inválido/indisponível → primeira disponível na ordem nfse, nfe, nfce.
- `/emissoes?x` → `/notas?documento=nfse&x`; `/notas-nfe` → `/notas?documento=nfe`.
- Testes e2e só via `npx playwright test` (build + preview), nunca dev server.

## Review Focus
1. Trocar a aba de situação da NFS-e não pode apagar `documento` da URL (a tela pularia de aba) — e2e "situação da NFS-e preserva o documento".
2. Trocar NF-e ↔ NFC-e deve zerar a aba de situação/rascunhos da anterior — `key` por modelo; coberto pelo e2e de troca de abas.
3. Enquanto `/empresas/ativa` carrega, `?documento=nfce` não pode pular para NFS-e — disponíveis = todos até carregar; e2e de deep link.
4. Empresa sem NFS-e (só NF-e) abrindo `/notas` sem parâmetro → NF-e.
5. Falha em `/empresas/ativa` → mostra as três abas (não some com tudo).

---

### Task 1: Gestão de notas

**Files:**
- Create: `frontend/src/lib/documentos.ts`, `frontend/src/pages/GestaoNotasPage.tsx`
- Modify: `frontend/src/App.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/pages/EmissoesPage.tsx`, `frontend/src/pages/NotasNfePage.tsx`, links em `PainelPage`, `ImportarCsvPage`, `EmissaoAvulsaPage`, `EmissaoNfePage`, `LoginPage`, `SelecionarEmpresaPage`, `AdminPlataformaPage`
- Test: `frontend/e2e/visual.spec.ts`

**Interfaces:**
- Produces: `type Documento = "nfse" | "nfe" | "nfce"`; `documentosDisponiveis(empresa: Pick<EmpresaAtiva,"emite_nfse"|"emite_nfe"|"emite_nfce"> | null): Documento[]` (null → os três); `documentoAtivo(param: string | null, disponiveis: Documento[]): Documento`.
- `EmissoesPage({ abasDocumento }: { abasDocumento?: ReactNode })`, `NotasNfePage({ modelo, abasDocumento }: { modelo: 55 | 65; abasDocumento?: ReactNode })`. Ambas com título "Gestão de notas".

- [ ] **Step 1: e2e (falham)** em `visual.spec.ts`:
  - `gestao de notas separa NFS-e, NF-e e NFC-e`: `/notas` → tabs "NFS-e" (selected), "NF-e", "NFC-e" no tablist "Documento"; h1 "Gestão de notas"; clica NF-e → URL `documento=nfe`, só notas modelo 55, link "Emitir NF-e"; clica NFC-e → só modelo 65, link "Emitir NFC-e"; captura `gestao-notas-nfce`.
  - `rotas antigas levam para a aba certa`: `/emissoes?status=rejeitada` → URL `/notas?documento=nfse&status=rejeitada`, tab "Rejeitadas" selected; `/notas-nfe` → `documento=nfe`.
  - `situação da NFS-e preserva o documento`: `/notas?documento=nfse`, clica "Autorizadas" → URL contém `documento=nfse` e `status=autorizada`.
  - `abas seguem os documentos da empresa`: route override de `/api/empresas/ativa` com `emite_nfce:false` → sem tab NFC-e; com só `emite_nfse` → sem tablist "Documento"; com só `emite_nfe` e `/notas` → h1 e link "Emitir NF-e".
  - `rascunhos ficam na aba do documento`: `?documento=nfe` → tab Rascunhos com contagem 0 e sem r1; `?documento=nfce` → r1 listado.
  - Ajustar testes existentes: capturas de `/emissoes`/`/notas-nfe` passam a `/notas?documento=nfse|nfe`; "aba Rascunhos lista e continua" usa `/notas?documento=nfce`.
- [ ] **Step 2:** `npx playwright test -g "gestao|rotas antigas|preserva|abas seguem|rascunhos ficam"` → FAIL.
- [ ] **Step 3:** implementar. `GestaoNotasPage` busca `obterEmpresaAtiva()` (falha → null), monta `<div className="abas abas-documento" role="tablist" aria-label="Documento">` só quando há mais de uma aba; clique usa `setParametros({ documento })` (zera parâmetros da aba anterior). NotasNfePage: `key={modelo}`, filtra `emissoes` por `modelo`, `listarRascunhosNfe(modelo)`, botão Emitir conforme modelo. EmissoesPage: `setParametros(p => { p.set/delete("status"); return p })`. Redirecionamento por componente que preserva `location.search`. Menu: um item `{ to: "/notas", label: "Gestão de notas", icone: Files, termos: "emissoes nfse nfe nfce danfe cupom rascunho notas rejeitadas autorizadas" }`; item ativo também em `/notas`. Links internos para `/notas?documento=...`; Login/SelecionarEmpresa/Admin navegam para `/notas`.
- [ ] **Step 4:** `npx tsc -b` limpo e `npx playwright test` → todos passam.
- [ ] **Step 5:** commit `feat: gestao de notas com abas por documento`.

### Task 2: E-mail no topo

**Files:** Modify `app/security.py`, `frontend/src/lib/jwt.ts`, `frontend/src/components/Layout.tsx`, `frontend/e2e/fixtures.ts`; Test `tests/test_security.py`, `frontend/e2e/visual.spec.ts`.

- [ ] **Step 1:** pytest `test_criar_token_grava_email_do_usuario`: `decode(criar_token(usuario))["email"] == usuario.email`. e2e `topo mostra o email do usuario`: TOKEN_FAKE ganha `email: "ana@exemplo.com"` → botão do menu do usuário com texto "ana@exemplo.com".
- [ ] **Step 2:** rodar → FAIL.
- [ ] **Step 3:** `"email": usuario.email` no payload; `PayloadToken.email?: string`; Layout exibe `payload?.email ?? payload?.sub`.
- [ ] **Step 4:** `pytest tests/test_security.py tests/test_auth.py` e `npx playwright test` → PASS.
- [ ] **Step 5:** commit `fix: topo mostra o email do usuario em vez do id`.
