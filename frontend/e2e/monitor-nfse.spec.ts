import { expect, test, type Page, type Route } from "@playwright/test";
import * as fx from "./fixtures";

const PASTA = `e2e/capturas/${process.env.CAPTURA ?? "atual"}`;

function json(route: Route, corpo: unknown, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(corpo) });
}

const BASE = {
  papel: "prestador", situacao: "autorizada", numero: "161", chave_acesso: "1".repeat(50),
  emitida_em: "2026-12-08T22:08:51-03:00", competencia: "2026-12-07",
  prestador_doc: "12345678000199", prestador_nome: "Lavanderia Exemplo Ltda",
  tomador_doc: "98765432000110", tomador_nome: "Clínica São José", descricao: "Serviço",
  valor_servico: "1000.00", valor_liquido: "1000.00", valor_iss: null, iss_retido: false,
  emitida_pelo_portal: false, no_sistema: true, emissao_ref: "1/14", alertas: [],
};
const EMITIDAS = [
  { ...BASE, id: "a" },
  {
    ...BASE, id: "b", numero: "149", chave_acesso: "2".repeat(50), valor_servico: "500.00", emissao_ref: "70000/136",
    emitida_pelo_portal: true, tomador_nome: "Mercado Azul",
    alertas: ["foi emitida pelo portal do governo", "valor R$ 500,00 (aqui: R$ 3.000,00)", "cliente diferente"],
  },
  { ...BASE, id: "c", numero: "150", no_sistema: false, emissao_ref: null, emitida_pelo_portal: true, situacao: "cancelada", valor_servico: "400.00" },
];
const TOMADAS = [{
  ...BASE, id: "d", papel: "tomador", numero: "88", prestador_nome: "Contabilidade Modelo", prestador_doc: "11222333000181",
  valor_servico: "850.00", valor_iss: "42.50", iss_retido: true, no_sistema: false, emissao_ref: null,
}];
const STATUS = { ultima_consulta_em: "2026-12-18T14:05:00-03:00", consultando: false, novas: 3, ultimo_erro: null, ilegiveis: 0 };

async function abrir(page: Page, opcoes: { status?: object; notas?: unknown[] } = {}) {
  await page.clock.setFixedTime(new Date("2026-12-18T15:00:00-03:00"));
  await page.addInitScript((t) => localStorage.setItem("nfse.token", t), fx.TOKEN_FAKE);
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/monitor-nfse/status") return json(route, { ...STATUS, ...opcoes.status });
    if (url.pathname === "/api/monitor-nfse") {
      return json(route, opcoes.notas ?? (url.searchParams.get("tipo") === "tomadas" ? TOMADAS : EMITIDAS));
    }
    if (url.pathname === "/api/empresas/ativa") return json(route, { ...fx.EMPRESA_DETALHE, emite_nfe: true, emite_nfce: true });
    return json(route, []);
  });
  await page.goto("/monitor-nfse");
}

test("emitidas: totais so das validas, origem e alerta", async ({ page }) => {
  await abrir(page);
  await expect(page.getByRole("heading", { level: 1, name: "Monitor de NFS-e" })).toBeVisible();
  await expect(page.getByText("2 notas válidas")).toBeVisible();
  await expect(page.locator(".rodape-grade")).toContainText("R$ 1.500,00");
  await expect(page.getByRole("row", { name: /161/ })).toContainText("Sistema (1/14)");
  await expect(page.getByRole("row", { name: /150/ })).toContainText("Portal do governo");
  await expect(page.getByText("1 nota não bate com o que está no sistema")).toBeVisible();
  await page.screenshot({ path: `${PASTA}/monitor-nfse.png`, fullPage: true });
  await page.getByRole("button", { name: "Ver só essas" }).click();
  await expect(page.getByRole("row")).toHaveCount(2);
});

test("tomadas mostram o prestador e o ISS retido", async ({ page }) => {
  await abrir(page);
  await page.getByRole("tab", { name: "Tomadas" }).click();
  await expect(page.getByRole("row", { name: /Contabilidade Modelo/ })).toContainText("R$ 42,50");
  await expect(page.getByRole("columnheader", { name: "Origem" })).toHaveCount(0);
});

test("filtra por competencia, situacao e busca", async ({ page }) => {
  await abrir(page);
  const pedido = page.waitForRequest((r) => r.url().includes("competencia=2026-11-01"));
  await page.getByLabel("Competência").selectOption("2026-11");
  await pedido;
  await page.getByLabel("Situação").selectOption("cancelada");
  await expect(page.getByRole("row")).toHaveCount(2);
  await page.getByLabel("Situação").selectOption("");
  await page.getByLabel("Buscar nota").fill("clinica sao");
  await expect(page.getByRole("row", { name: /Mercado Azul/ })).toHaveCount(0);
  await expect(page.getByRole("row", { name: /161/ })).toBeVisible();
});

test("atualizar agora acompanha a consulta e recarrega a lista", async ({ page }) => {
  await abrir(page, { notas: [] });
  // Carga inicial concluida: daqui em diante so conta o acompanhamento.
  await expect(page.getByText("Nenhuma nota emitida em dezembro de 2026.")).toBeVisible();
  let consultas = 0;
  await page.route("**/api/monitor-nfse/atualizar", (route) => json(route, { ...STATUS, consultando: true, novas: 0 }, 202));
  await page.route("**/api/monitor-nfse/status", (route) => { consultas += 1; return json(route, { ...STATUS, novas: 1 }); });
  await page.route("**/api/monitor-nfse?**", (route) => json(route, [EMITIDAS[0]]));
  await page.getByRole("button", { name: "Atualizar agora" }).click();
  await expect(page.getByRole("button", { name: /Consultando o governo/ })).toBeDisabled();
  await expect(page.getByRole("row", { name: /161/ })).toBeVisible({ timeout: 10_000 });
  expect(consultas).toBe(1);
  await expect(page.getByRole("button", { name: "Atualizar agora" })).toBeEnabled();
});

test("mostra o motivo da falha e mantem as notas", async ({ page }) => {
  await abrir(page, { status: { ultimo_erro: "O certificado cadastrado não é desta empresa" } });
  await expect(page.getByRole("alert")).toContainText("não é desta empresa");
  await expect(page.getByRole("row", { name: /161/ })).toBeVisible();
});

test("esta no menu e na primeira carga explica a espera", async ({ page }) => {
  await abrir(page, { notas: [], status: { ultima_consulta_em: null, consultando: true, novas: 0 } });
  await expect(page.getByRole("link", { name: "Monitor de NFS-e" })).toBeVisible();
  await expect(page.getByText("Buscando suas notas no governo pela primeira vez.")).toBeVisible();
});

test("cabe no celular", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await abrir(page);
  await expect(page.getByRole("row", { name: /161/ })).toBeVisible();
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
  await page.screenshot({ path: `${PASTA}/mobile-monitor-nfse.png`, fullPage: true });
});
