import { expect, test, type Page, type Route } from "@playwright/test";
import * as fx from "./fixtures";

const PASTA = `e2e/capturas/${process.env.CAPTURA ?? "atual"}`;
const OUTRA = fx.EMPRESAS_VINCULADAS[1];

function json(route: Route, corpo: unknown, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(corpo) });
}

function token(empresaId: string, admin = false) {
  const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
  return `${b64({ alg: "HS256" })}.${b64({
    sub: fx.USUARIO_ID, email: "operador@exemplo.com.br", eh_admin_plataforma: admin,
    empresa_id: empresaId, papel: "admin", exp: 4102444800,
  })}.x`;
}

// A API falsa responde conforme a empresa do token recebido, como a de verdade.
async function abrir(page: Page, caminho: string, opcoes: { admin?: boolean; vinculos?: unknown[]; falhaTroca?: boolean } = {}) {
  const { admin = false, vinculos = fx.EMPRESAS_VINCULADAS, falhaTroca = false } = opcoes;
  await page.context().route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    const naOutra = route.request().headers().authorization === `Bearer ${token(OUTRA.empresa_id, admin)}`;
    if (url.pathname === "/api/auth/empresas") return json(route, vinculos);
    if (url.pathname === "/api/empresas") {
      return json(route, fx.EMPRESAS_VINCULADAS.map((e) => ({ id: e.empresa_id, cnpj: e.cnpj, razao_social: e.razao_social })));
    }
    if (url.pathname === "/api/auth/trocar-empresa") {
      if (falhaTroca) return json(route, { detail: "Sem acesso a essa empresa" }, 403);
      return json(route, { access_token: token(route.request().postDataJSON().empresa_id, admin), token_type: "bearer" });
    }
    if (url.pathname === "/api/empresas/ativa") {
      const dados = { ...fx.EMPRESA_DETALHE, emite_nfe: true, emite_nfce: true };
      return json(route, naOutra ? { ...dados, cnpj: OUTRA.cnpj, razao_social: OUTRA.razao_social } : dados);
    }
    if (url.pathname === "/api/clientes") return json(route, naOutra ? [] : fx.CLIENTES);
    if (url.pathname === "/api/produtos") return json(route, naOutra ? [] : fx.PRODUTOS);
    return json(route, []);
  });
  await page.goto("/login");
  await page.evaluate((t) => localStorage.setItem("nfse.token", t), token(fx.EMPRESA_ID, admin));
  await page.goto(caminho);
}

const seletor = (page: Page) => page.getByTitle("Trocar de empresa");

test("troca de empresa pelo topo sem sair da tela e recarrega os dados", async ({ page }) => {
  await abrir(page, "/clientes?antigo=1");
  await expect(page.getByText(fx.CLIENTES[0].nome).first()).toBeVisible();
  await seletor(page).click();
  await expect(page.getByRole("option")).toHaveCount(2);
  await page.screenshot({ path: `${PASTA}/trocar-empresa.png` });
  await page.getByRole("option", { name: /Clínica São José/ }).click();
  await expect(seletor(page)).toContainText("Clínica São José");
  await expect(page).toHaveURL(/\/clientes$/);
  await expect(page.getByText(fx.CLIENTES[0].nome)).toHaveCount(0);
  await expect(page.getByRole("listbox")).toHaveCount(0);
});

test("busca por nome sem acento ou CNPJ e escolhe pelo teclado", async ({ page }) => {
  await abrir(page, "/clientes");
  await seletor(page).click();
  const campo = page.getByLabel("Buscar empresa");
  await expect(campo).toBeFocused();
  await campo.fill("98.765");
  await expect(page.getByRole("option")).toHaveCount(1);
  await campo.fill("clinica sao");
  await expect(page.getByRole("option")).toHaveCount(1);
  await campo.press("Enter");
  await expect(seletor(page)).toContainText("Clínica São José");
  await seletor(page).click();
  await campo.press("Escape");
  await expect(campo).toHaveCount(0);
  await expect(seletor(page)).toBeFocused();
});

test("admin da plataforma ve todas as empresas, mesmo com um vinculo so", async ({ page }) => {
  await abrir(page, "/clientes", { admin: true, vinculos: [fx.EMPRESAS_VINCULADAS[0]] });
  await seletor(page).click();
  await page.getByRole("option", { name: /Clínica São José/ }).click();
  await expect(seletor(page)).toContainText("Clínica São José");
});

test("quem tem uma empresa so nao ve o seletor", async ({ page }) => {
  await abrir(page, "/clientes", { vinculos: [fx.EMPRESAS_VINCULADAS[0]] });
  await expect(page.locator(".barra-empresa")).toContainText("Lavanderia Exemplo");
  await expect(seletor(page)).toHaveCount(0);
});

test("falha na troca mostra o motivo e mantem a empresa", async ({ page }) => {
  await abrir(page, "/clientes", { falhaTroca: true });
  await seletor(page).click();
  await page.getByRole("option", { name: /Clínica São José/ }).click();
  await expect(page.getByRole("alert")).toContainText("Sem acesso a essa empresa");
  await expect(seletor(page)).toContainText("Lavanderia Exemplo");
});

test("outra aba aberta acompanha a troca", async ({ page, context }) => {
  await abrir(page, "/clientes");
  const outraAba = await context.newPage();
  await outraAba.goto("/clientes");
  await expect(seletor(outraAba)).toContainText("Lavanderia Exemplo");
  await seletor(page).click();
  await page.getByRole("option", { name: /Clínica São José/ }).click();
  await expect(seletor(outraAba)).toContainText("Clínica São José");
  await expect(outraAba.getByText(fx.CLIENTES[0].nome)).toHaveCount(0);
});

test("NF-e em preenchimento fica guardada na empresa de origem", async ({ page }) => {
  await abrir(page, "/emitir-nfe");
  await page.locator('[id^="qtd-"]').first().fill("3");
  await seletor(page).click();
  await page.getByRole("option", { name: /Clínica São José/ }).click();
  await expect(seletor(page)).toContainText("Clínica São José");
  // Passa da espera de 2 s do salvamento local: nada pode cair na empresa nova.
  await page.waitForTimeout(2500);
  const rascunhos = await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("nfe.rascunho.")));
  expect(rascunhos).toEqual([`nfe.rascunho.${fx.EMPRESA_ID}.${fx.USUARIO_ID}.55.novo`]);
});

test("cabe no celular", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await abrir(page, "/clientes");
  await seletor(page).click();
  await expect(page.getByRole("option")).toHaveCount(2);
  const caixa = await page.locator(".seletor-empresa-painel").boundingBox();
  expect(caixa!.x).toBeGreaterThanOrEqual(0);
  expect(caixa!.x + caixa!.width).toBeLessThanOrEqual(390);
  await page.screenshot({ path: `${PASTA}/mobile-trocar-empresa.png` });
});
