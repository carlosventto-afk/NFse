import { expect, test, type Page, type Route } from "@playwright/test";
import * as fx from "./fixtures";

// Captura cada tela com a API mockada, para comparar visual antes/depois.
// Uso: CAPTURA=depois npx playwright test   (saida em e2e/capturas/<CAPTURA>/)
const ROTULO = process.env.CAPTURA ?? "atual";
const PASTA = `e2e/capturas/${ROTULO}`;

function json(route: Route, corpo: unknown, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(corpo) });
}

async function mockarApi(page: Page) {
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    const caminho = url.pathname;
    const metodo = route.request().method();

    if (caminho === "/api/auth/empresas") return json(route, fx.EMPRESAS_VINCULADAS);
    if (caminho === "/api/empresas/mim") return json(route, fx.EMPRESA_DETALHE);
    if (caminho === "/api/empresas" && metodo === "GET") return json(route, [{ id: "e1", cnpj: "12345678000199", razao_social: "Lavanderia Exemplo Ltda" }]);
    if (caminho === "/api/planos") return json(route, [{ id: "p1", nome: "Basico", limite_empresas: 1 }, { id: "p2", nome: "Profissional", limite_empresas: 5 }]);
    if (caminho === "/api/empresas/ativa") {
      const { cnpj, razao_social, ambiente } = fx.EMPRESA_DETALHE;
      return json(route, { cnpj, razao_social, ambiente });
    }
    if (caminho === "/api/empresas/numeracao") return json(route, fx.NUMERACAO);
    if (caminho === "/api/empresas/numeracao-nfe") return json(route, fx.NUMERACAO_NFE);
    if (caminho === "/api/empresas/numeracao-nfce") return json(route, { serie: "1", proximo_numero: 23 });
    if (caminho.startsWith("/api/dashboard/resumo")) return json(route, fx.DASHBOARD);
    if (caminho === "/api/emissoes/csv/preview" && metodo === "POST") return json(route, fx.PREVIA_IMPORTACAO);
    if (caminho === "/api/emissoes" && metodo === "GET") {
      const status = url.searchParams.get("status");
      return json(route, status ? fx.EMISSOES.filter((e) => e.status === status) : fx.EMISSOES);
    }
    if (caminho === "/api/emissoes-nfe") return json(route, fx.EMISSOES_NFE);
    if (caminho === "/api/clientes") return json(route, fx.CLIENTES);
    if (caminho === "/api/modelos-descricao") return json(route, fx.MODELOS);
    if (caminho === "/api/produtos") return json(route, fx.PRODUTOS);
    if (caminho === "/api/municipios") {
      const codigo = url.searchParams.get("codigo");
      const lista = [
        { codigo: "1501402", nome: "Belém", uf: "PA" },
        { codigo: "1500800", nome: "Ananindeua", uf: "PA" },
        { codigo: "2501906", nome: "Belém", uf: "PB" },
      ];
      return json(route, codigo ? lista.filter((m) => m.codigo === codigo) : lista);
    }
    if (caminho === "/api/emissoes-nfe/sefaz/status") {
      return json(route, {
        em_operacao: true, ambiente: "homologacao", autorizador: "SVRS", codigo: "107", mensagem: "Servico em Operacao",
      });
    }
    return json(route, { detail: `sem mock para ${metodo} ${caminho}` }, 404);
  });
}

async function logado(page: Page) {
  await page.addInitScript((token) => localStorage.setItem("nfse.token", token), fx.TOKEN_FAKE);
  await mockarApi(page);
}

async function capturar(page: Page, nome: string) {
  await page.waitForLoadState("networkidle");
  // fontes web e animacoes de entrada (recharts) estabilizarem
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${PASTA}/${nome}.png`, fullPage: true });
}

const TELAS: Array<[string, string]> = [
  ["painel", "/painel"],
  ["emissoes", "/emissoes"],
  ["emissao-avulsa", "/emissao-avulsa"],
  ["importar", "/importar-csv"],
  ["clientes", "/clientes"],
  ["produtos", "/produtos"],
  ["notas-nfe", "/notas-nfe"],
  ["emitir-nfe", "/emitir-nfe"],
  ["emitir-nfce", "/emitir-nfce"],
  ["configuracoes", "/editar-empresa"],
  ["cadastro-empresa", "/cadastro-empresa"],
  ["selecionar-empresa", "/selecionar-empresa"],
  ["admin-plataforma", "/admin-plataforma"],
];

for (const [nome, rota] of TELAS) {
  test(`tela ${nome}`, async ({ page }) => {
    await logado(page);
    await page.goto(rota);
    await capturar(page, nome);
  });
}

test("tela importar com previa", async ({ page }) => {
  await logado(page);
  await page.goto("/importar-csv");
  await page.setInputFiles("input[type=file]", {
    name: "vendas_2026-11.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("CNPJ;IDENTIFICADOR DA COBRANCA\n"),
  });
  await page.getByRole("button", { name: /conferir planilha/i }).click();
  await capturar(page, "importar-previa");
});

for (const [nome, rota, botao] of [
  ["clientes-novo", "/clientes", /novo cliente/i],
  ["produtos-editar", "/produtos", /oleo diesel/i],
  ["produtos-editar-sabao", "/produtos", /sabao liquido/i],
] as const) {
  test(`tela ${nome}`, async ({ page }) => {
    await logado(page);
    await page.goto(rota);
    await page.getByRole("button", { name: botao }).first().click();
    await capturar(page, nome);
  });
}

test("tela cadastro empresa so de nf-e", async ({ page }) => {
  await logado(page);
  await page.goto("/cadastro-empresa");
  await page.getByLabel(/emite NFS-e/i).uncheck();
  await capturar(page, "cadastro-empresa-sem-nfse");
});

test("tela login", async ({ page }) => {
  await mockarApi(page);
  await page.goto("/login");
  await capturar(page, "login");
});

test.describe("mobile", () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  for (const [nome, rota] of [["painel", "/painel"], ["emissoes", "/emissoes"]] as const) {
    test(`mobile ${nome}`, async ({ page }) => {
      await logado(page);
      await page.goto(rota);
      await capturar(page, `mobile-${nome}`);
    });
  }
});

test("tela configuracoes nfe com teste da sefaz", async ({ page }) => {
  await logado(page);
  await page.goto("/editar-empresa#nfe");
  await page.getByRole("button", { name: /testar conexão/i }).click();
  await page.getByText(/conectado/i).waitFor();
  await page.locator("#nfe").screenshot({ path: `${PASTA}/configuracoes-nfe.png` });
});

test("tela emitir nfe com cliente sem endereco", async ({ page }) => {
  await logado(page);
  await page.goto("/emitir-nfe");
  await page.locator("#cliente").fill("Clinica");
  await page.getByRole("option", { name: /clinica exemplo/i }).click();
  await capturar(page, "emitir-nfe-cliente");
});

test("campo de municipio do cliente", async ({ page }) => {
  await logado(page);
  await page.goto("/clientes");
  await page.getByRole("button", { name: /hotel exemplo/i }).first().click();
  const campo = page.locator("#municipio_ibge");
  await campo.waitFor();
  await campo.fill("bel");
  await page.getByRole("option").first().waitFor();
  await capturar(page, "clientes-municipio");
});


// Regressão: o painel lateral devolvia o foco ao primeiro campo a cada tecla digitada.
for (const [rota, botao, campo] of [
  ["/produtos", /novo produto/i, "#descricao"],
  ["/clientes", /novo cliente/i, "#email"],
] as const) {
  test(`painel de ${rota} mantém o foco no campo que está sendo digitado`, async ({ page }) => {
    await logado(page);
    await page.goto(rota);
    await page.getByRole("button", { name: botao }).first().click();
    await page.locator(campo).click();
    await page.keyboard.type("abc");
    await expect(page.locator(campo)).toBeFocused();
    await expect(page.locator(campo)).toHaveValue(/abc$/);
  });
}
