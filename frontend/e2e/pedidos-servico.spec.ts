import { expect, test, type Page, type Route } from "@playwright/test";
import * as fx from "./fixtures";

function json(route: Route, corpo: unknown, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(corpo) });
}

function token(papel: "admin" | "operador") {
  const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
  return `${b64({ alg: "HS256" })}.${b64({
    sub: fx.USUARIO_ID, email: "operador@exemplo.com.br", eh_admin_plataforma: false,
    empresa_id: fx.EMPRESA_ID, papel, exp: 4102444800,
  })}.x`;
}

const pedido = (id: string, produto: string, valor: string, status = "aguardando_emissao") => ({
  id, status, valor, descricao: `Lavagem ${produto}`, data_vencimento: "2026-12-10", competencia: "2026-12-01",
  produto, tipo_produto: "credito", bandeira: "Visa", codigo_autorizacao: "A1", stone_charge_id: null,
  cliente_id: null, cliente_nome: null, criada_em: "2026-12-10T10:00:00Z",
});

type Capturas = {
  aprovar?: { ids: string[] }; recusar?: { ids: string[] }; reabrir?: { ids: string[] };
  patch?: Record<string, unknown>; put?: Record<string, unknown>;
};

async function abrir(page: Page, opcoes: { papel?: "admin" | "operador"; patch409?: boolean } = {}): Promise<Capturas> {
  const { papel = "admin", patch409 = false } = opcoes;
  const capturas: Capturas = {};
  let pedidos = [
    pedido("p1", "Crédito à vista", "50.00"),
    pedido("p2", "Débito", "30.00"),
    pedido("p3", "Pix", "20.00"),
  ];
  let modo = "manual";
  await page.addInitScript((t) => localStorage.setItem("nfse.token", t), token(papel));
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    const metodo = route.request().method();
    const caminho = url.pathname;
    if (caminho === "/api/auth/empresas") return json(route, fx.EMPRESAS_VINCULADAS);
    if (caminho === "/api/empresas/ativa") return json(route, { ...fx.EMPRESA_DETALHE, emite_nfe: true, emite_nfce: true });
    if (caminho === "/api/clientes") return json(route, fx.CLIENTES);
    if (caminho === "/api/pedidos-servico" && metodo === "GET") {
      const alvo = url.searchParams.get("status") === "recusado" ? "recusado" : "aguardando_emissao";
      return json(route, pedidos.filter((p) => p.status === alvo));
    }
    if (caminho === "/api/pedidos-servico/configuracao") {
      if (metodo === "PUT") { capturas.put = route.request().postDataJSON(); modo = capturas.put!.modo_emissao as string; }
      return json(route, { modo_emissao: modo });
    }
    const lote = caminho.match(/^\/api\/pedidos-servico\/(aprovar|recusar|reabrir)$/);
    if (lote && metodo === "POST") {
      const corpo = route.request().postDataJSON() as { ids: string[] };
      capturas[lote[1] as "aprovar"] = corpo;
      const novo = { aprovar: "autorizada", recusar: "recusado", reabrir: "aguardando_emissao" }[lote[1]]!;
      pedidos = pedidos.map((p) => (corpo.ids.includes(p.id) ? { ...p, status: novo } : p));
      return json(route, { processadas: corpo.ids.length, puladas: 0 });
    }
    if (caminho.startsWith("/api/pedidos-servico/") && metodo === "PATCH") {
      capturas.patch = route.request().postDataJSON();
      if (patch409) return json(route, { detail: "So e possivel editar pedidos aguardando emissao" }, 409);
      return json(route, { ...pedidos[0], ...capturas.patch, cliente_nome: "Hotel Exemplo Belem Ltda" });
    }
    return json(route, []);
  });
  await page.goto("/pedidos-servico");
  return capturas;
}

test("lista 3 pedidos e aprova 2 selecionados em bloco", async ({ page }) => {
  const capturas = await abrir(page);
  await expect(page.getByRole("row")).toHaveCount(4); // cabecalho + 3
  await page.getByLabel("Selecionar pedido Crédito à vista").check();
  await page.getByLabel("Selecionar pedido Débito").check();
  await page.getByRole("button", { name: "Aprovar selecionados" }).click();
  await expect.poll(() => capturas.aprovar).toEqual({ ids: ["p1", "p2"] });
  await expect(page.getByRole("status")).toContainText("2 pedidos aprovados");
  await expect(page.getByRole("row")).toHaveCount(2);
});

test("recusa individual e reabre pela aba Recusados", async ({ page }) => {
  const capturas = await abrir(page);
  await page.getByRole("row", { name: /Pix/ }).getByRole("button", { name: "Recusar" }).click();
  await expect.poll(() => capturas.recusar).toEqual({ ids: ["p3"] });
  await expect(page.getByRole("row")).toHaveCount(3);

  await page.getByRole("tab", { name: /Recusados/ }).click();
  await expect(page.getByRole("row", { name: /Pix/ })).toBeVisible();
  await expect(page.getByText("Recusado", { exact: true })).toBeVisible();
  await page.getByRole("row", { name: /Pix/ }).getByRole("button", { name: "Reabrir" }).click();
  await expect.poll(() => capturas.reabrir).toEqual({ ids: ["p3"] });
});

test("painel lateral salva cliente e descricao", async ({ page }) => {
  const capturas = await abrir(page);
  await page.getByRole("row", { name: /Crédito à vista/ }).getByRole("button", { name: "Editar" }).click();
  await page.getByLabel("Cliente").selectOption({ label: "Hotel Exemplo Belem Ltda" });
  await page.getByLabel("Descrição do serviço").fill("Enxoval do hotel");
  await page.getByRole("button", { name: "Salvar alterações" }).click();
  await expect.poll(() => capturas.patch).toEqual({ cliente_id: "c1", descricao: "Enxoval do hotel" });
});

test("salvar so a descricao nao envia cliente_id", async ({ page }) => {
  const capturas = await abrir(page);
  await page.getByRole("row", { name: /Pix/ }).getByRole("button", { name: "Editar" }).click();
  await expect(page.getByLabel("Cliente")).toHaveValue("");
  await expect(page.getByLabel("Cliente").locator("option").first()).toBeDisabled();
  await page.getByLabel("Descrição do serviço").fill("Só descrição");
  await page.getByRole("button", { name: "Salvar alterações" }).click();
  await expect.poll(() => capturas.patch).toEqual({ descricao: "Só descrição" });
});

test("erro 409 do PATCH aparece em texto", async ({ page }) => {
  await abrir(page, { patch409: true });
  await page.getByRole("row", { name: /Débito/ }).getByRole("button", { name: "Editar" }).click();
  await page.getByLabel("Descrição do serviço").fill("Outra");
  await page.getByRole("button", { name: "Salvar alterações" }).click();
  await expect(page.getByRole("alert")).toContainText("So e possivel editar pedidos aguardando emissao");
});

test("admin troca o modo para automatica", async ({ page }) => {
  const capturas = await abrir(page, { papel: "admin" });
  await expect(page.getByText("Automática: vendas novas já são emitidas")).toBeVisible();
  await page.getByLabel("Modo de emissão").selectOption("automatico");
  await expect.poll(() => capturas.put).toEqual({ modo_emissao: "automatico" });
});

test("operador nao consegue trocar o modo", async ({ page }) => {
  await abrir(page, { papel: "operador" });
  await expect(page.getByLabel("Modo de emissão")).toBeDisabled();
});
