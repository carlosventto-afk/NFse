import { expect, test, type Page, type Route } from "@playwright/test";
import * as fx from "./fixtures";

function json(route: Route, corpo: unknown, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(corpo) });
}

const FORMAS = [
  { id: "f-din", nome: "Dinheiro", codigo_tpag: "01", cnpj_credenciadora: null, bandeira: null, ativo: true },
  { id: "f-cre", nome: "Cartão Stone crédito", codigo_tpag: "03", cnpj_credenciadora: "11222333000181", bandeira: "02", ativo: true },
  { id: "f-pix", nome: "PIX", codigo_tpag: "17", cnpj_credenciadora: null, bandeira: null, ativo: true },
];

type Capturas = { postForma?: Record<string, unknown>; postNota?: Record<string, unknown> };

// API falsa: so o que estas telas usam; registra os corpos enviados.
async function abrir(page: Page, caminho: string, opcoes: { erroAoCriar?: boolean } = {}): Promise<Capturas> {
  const capturas: Capturas = {};
  await page.addInitScript((token) => localStorage.setItem("nfse.token", token), fx.TOKEN_FAKE);
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    const metodo = route.request().method();
    const caminhoApi = url.pathname;
    if (caminhoApi === "/api/auth/empresas") return json(route, fx.EMPRESAS_VINCULADAS);
    if (caminhoApi === "/api/empresas/ativa") return json(route, { ...fx.EMPRESA_DETALHE, emite_nfe: true, emite_nfce: true });
    if (caminhoApi === "/api/formas-pagamento" && metodo === "GET") return json(route, FORMAS);
    if (caminhoApi === "/api/formas-pagamento" && metodo === "POST") {
      capturas.postForma = route.request().postDataJSON();
      if (opcoes.erroAoCriar) {
        return json(route, { detail: [{ loc: ["body", "bandeira"], msg: "Value error, cnpj_credenciadora e bandeira devem ser informados juntos" }] }, 422);
      }
      return json(route, { id: "f-nova", ativo: true, ...capturas.postForma }, 201);
    }
    if (caminhoApi === "/api/emissoes-nfe" && metodo === "POST") {
      capturas.postNota = route.request().postDataJSON();
      return json(route, { ...fx.EMISSOES_NFE[0], status: "pendente" }, 201);
    }
    if (caminhoApi === "/api/clientes") return json(route, fx.CLIENTES);
    if (caminhoApi === "/api/produtos") return json(route, fx.PRODUTOS);
    if (caminhoApi === "/api/rascunhos-nfe") return json(route, []);
    return json(route, []);
  });
  await page.goto(caminho);
  return capturas;
}

test("lista as formas, cadastra cartao com credenciadora e bandeira", async ({ page }) => {
  const capturas = await abrir(page, "/formas-pagamento");
  await expect(page.getByRole("button", { name: "Cartão Stone crédito" }).first()).toBeVisible();
  await expect(page.getByText("Mastercard · 11222333000181")).toBeVisible();

  await page.getByRole("button", { name: /nova forma/i }).click();
  await page.getByLabel("Nome").fill("Cartão Cielo débito");
  await page.getByLabel("Meio de pagamento (tPag)").selectOption("04");
  await page.getByLabel("CNPJ da credenciadora").fill("01.027.058/0001-91");
  await page.getByLabel("Bandeira").selectOption("01");
  await page.getByRole("button", { name: "Criar forma" }).click();

  await expect.poll(() => capturas.postForma).toEqual({
    nome: "Cartão Cielo débito", codigo_tpag: "04", cnpj_credenciadora: "01027058000191", bandeira: "01",
  });
});

test("meio que nao e cartao esconde os dados do cartao", async ({ page }) => {
  await abrir(page, "/formas-pagamento");
  await page.getByRole("button", { name: /nova forma/i }).click();
  await expect(page.getByLabel("Bandeira")).toBeVisible();
  await page.getByLabel("Meio de pagamento (tPag)").selectOption("17");
  await expect(page.getByLabel("Bandeira")).toHaveCount(0);
});

test("erro 422 da api aparece legivel, com o nome do campo", async ({ page }) => {
  await abrir(page, "/formas-pagamento", { erroAoCriar: true });
  await page.getByRole("button", { name: /nova forma/i }).click();
  await page.getByLabel("Nome").fill("Cartão X");
  await page.getByRole("button", { name: "Criar forma" }).click();
  await expect(page.getByRole("alert")).toContainText("bandeira: cnpj_credenciadora e bandeira devem ser informados juntos");
  await expect(page.getByRole("alert")).not.toContainText("[object Object]");
});

test("emissao lista as formas cadastradas e envia a escolhida", async ({ page }) => {
  const capturas = await abrir(page, "/emitir-nfce");
  const select = page.locator("#pagamento");
  await expect(select.locator("option")).toHaveText(["Dinheiro", "Cartão Stone crédito", "PIX"]);
  await expect(select).toHaveValue("f-din"); // NFC-e abre em dinheiro (01)

  await select.selectOption("f-cre");
  await page.locator("[id^=produto-]").first().fill("Sabao");
  await page.getByRole("option", { name: /sabao liquido/i }).click();
  await page.getByRole("button", { name: "Emitir NFC-e" }).click();

  await expect.poll(() => capturas.postNota).toMatchObject({ forma_pagamento: "03", forma_pagamento_id: "f-cre" });
});
