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
      const { cnpj, razao_social, ambiente, ambiente_nfe, ambiente_nfce, emite_nfse } = fx.EMPRESA_DETALHE;
      return json(route, {
        cnpj, razao_social, ambiente, ambiente_nfe, ambiente_nfce, emite_nfse, emite_nfe: true, emite_nfce: true,
      });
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
    const notaNfe = fx.EMISSOES_NFE.find((e) => caminho.startsWith(`/api/emissoes-nfe/${e.id}`));
    if (notaNfe && caminho === `/api/emissoes-nfe/${notaNfe.id}` && metodo === "GET") return json(route, notaNfe);
    if (notaNfe && caminho === `/api/emissoes-nfe/${notaNfe.id}` && metodo === "PUT") {
      return json(route, { ...notaNfe, status: "pendente", erros: null });
    }
    if (notaNfe && caminho === `/api/emissoes-nfe/${notaNfe.id}/reenviar` && metodo === "POST") {
      return json(route, { ...notaNfe, status: "pendente", erros: null });
    }
    if (caminho === "/api/rascunhos-nfe" && metodo === "GET") {
      const modelo = url.searchParams.get("modelo");
      const lista = fx.RASCUNHOS_NFE.filter((r) => !modelo || String(r.modelo) === modelo);
      return json(route, lista.map(({ dados: _dados, ...resumo }) => resumo));
    }
    const rascunho = fx.RASCUNHOS_NFE.find((r) => caminho === `/api/rascunhos-nfe/${r.id}`);
    if (rascunho && metodo === "GET") return json(route, rascunho);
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
  ["emissoes", "/notas?documento=nfse"],
  ["emissao-avulsa", "/emissao-avulsa"],
  ["importar", "/importar-csv"],
  ["clientes", "/clientes"],
  ["produtos", "/produtos"],
  ["notas-nfe", "/notas?documento=nfe"],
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

  for (const [nome, rota] of [["painel", "/painel"], ["emissoes", "/notas?documento=nfse"]] as const) {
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
  await page.locator("#nfe").getByRole("button", { name: /testar conexão/i }).click();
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


// --- Rascunhos das telas Emitir NF-e/NFC-e ----------------------------------

const CHAVE_LOCAL_R1 = `nfe.rascunho.${fx.EMPRESA_ID}.${fx.USUARIO_ID}.65.r1`;

async function preencherNfce(page: Page) {
  await page.goto("/emitir-nfce");
  await page.locator('[id^="produto-"]').first().fill("Sabao");
  await page.getByRole("option", { name: /sabao liquido/i }).click();
  await page.locator('[id^="qtd-"]').first().fill("3");
  await page.waitForTimeout(2500);
}

test("rascunho local volta depois de recarregar", async ({ page }) => {
  await logado(page);
  await preencherNfce(page);
  await page.reload();
  await expect(page.getByText(/você tem uma nota não emitida/i)).toBeVisible();
  await capturar(page, "emitir-nfce-rascunho");
  await page.getByRole("button", { name: "Continuar" }).click();
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("3");
});

test("descartar limpa o rascunho local", async ({ page }) => {
  await logado(page);
  await preencherNfce(page);
  await page.reload();
  await page.getByRole("button", { name: "Descartar" }).click();
  await page.reload();
  await page.waitForLoadState("networkidle");
  await expect(page.getByText(/você tem uma nota não emitida/i)).toHaveCount(0);
});

test("salvar rascunho chama o servidor e mostra a hora", async ({ page }) => {
  await logado(page);
  let corpo: { modelo?: number; resumo?: string } = {};
  await page.route("**/api/rascunhos-nfe", (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    corpo = route.request().postDataJSON();
    return json(route, {
      id: "r9", modelo: 65, resumo: corpo.resumo, atualizado_em: new Date().toISOString(),
      atualizado_por_email: "operador@exemplo.com.br", dados: {},
    }, 201);
  });
  await preencherNfce(page);
  await page.getByRole("button", { name: /salvar rascunho/i }).click();
  await expect(page.getByText(/rascunho salvo às/i)).toBeVisible();
  expect(corpo.modelo).toBe(65);
  expect(corpo.resumo).toMatch(/^NFC-e · 1 item · R\$/);
});

test("aba Rascunhos lista e continua", async ({ page }) => {
  await logado(page);
  await page.goto("/notas?documento=nfce");
  await page.getByRole("tab", { name: /rascunhos/i }).click();
  await expect(page.getByText("NFC-e · 1 item · R$ 44,50")).toBeVisible();
  await capturar(page, "notas-nfe-rascunhos");
  await page.getByRole("row", { name: /NFC-e · 1 item/ }).getByRole("link", { name: "Continuar" }).click();
  await expect(page).toHaveURL(/\/emitir-nfce\?rascunho=r1$/);
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("5");
});

test("alteracao local mais nova vence a do servidor", async ({ page }) => {
  await logado(page);
  const dados = { ...fx.RASCUNHOS_NFE[0].dados, itens: [{ ...fx.RASCUNHOS_NFE[0].dados.itens[0], quantidade: "7" }] };
  await page.addInitScript(([chave, valor]) => localStorage.setItem(chave, valor), [
    CHAVE_LOCAL_R1, JSON.stringify({ salvo_em: "2026-12-11T10:00:00Z", dados }),
  ] as const);
  await page.goto("/emitir-nfce?rascunho=r1");
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("7");
  await expect(page.getByText(/ainda não enviadas/i)).toBeVisible();
});

test("rascunho que sumiu oferece salvar como novo", async ({ page }) => {
  await logado(page);
  await page.goto("/emitir-nfe?rascunho=r404");
  await expect(page.getByText(/foi emitido ou excluído por outra pessoa/i)).toBeVisible();
  await expect(page.getByRole("button", { name: "Descartar" })).toBeVisible();
  await expect(page.getByRole("button", { name: /salvar como novo/i })).toBeVisible();
});

test("emitir com rascunho envia rascunho_id e 409 avisa", async ({ page }) => {
  await logado(page);
  let enviado: { rascunho_id?: string } = {};
  await page.route("**/api/emissoes-nfe", (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    enviado = route.request().postDataJSON();
    return json(route, {
      detail: "Esta nota já foi emitida a partir deste rascunho, ou ele foi excluído — confira em Notas NF-e antes de emitir de novo",
    }, 409);
  });
  await page.goto("/emitir-nfce?rascunho=r1");
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("5");
  await page.getByRole("button", { name: /emitir nfc-e/i }).click();
  await expect(page.getByRole("alert")).toContainText("Notas NF-e");
  expect(enviado.rascunho_id).toBe("r1");
});

// Correcoes da revisao final.
test("falha ao abrir rascunho nao deixa a tela ligada a ele", async ({ page }) => {
  await logado(page);
  const chamadas: string[] = [];
  await page.route("**/api/rascunhos-nfe**", (route) => {
    const req = route.request();
    const caminho = new URL(req.url()).pathname;
    if (caminho === "/api/rascunhos-nfe/r500" && req.method() === "GET") return json(route, { detail: "erro" }, 500);
    if (req.method() === "GET") return route.fallback();
    chamadas.push(`${req.method()} ${caminho}`);
    return json(route, {
      id: "r10", modelo: 65, resumo: "x", atualizado_em: new Date().toISOString(),
      atualizado_por_email: "operador@exemplo.com.br", dados: {},
    }, 201);
  });
  await page.goto("/emitir-nfce?rascunho=r500");
  await expect(page.getByText(/não foi possível abrir o rascunho/i)).toBeVisible();
  await page.locator('[id^="produto-"]').first().fill("Sabao");
  await page.getByRole("option", { name: /sabao liquido/i }).click();
  await page.getByRole("button", { name: /salvar rascunho/i }).click();
  await expect(page.getByText(/rascunho salvo às/i)).toBeVisible();
  expect(chamadas).toEqual(["POST /api/rascunhos-nfe"]);
});

test("emitir que falha sem 409 mantem a copia local", async ({ page }) => {
  await logado(page);
  await page.route("**/api/emissoes-nfe", (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    return json(route, { detail: "Servidor indisponível" }, 500);
  });
  await page.goto("/emitir-nfce");
  await page.locator('[id^="produto-"]').first().fill("Sabao");
  await page.getByRole("option", { name: /sabao liquido/i }).click();
  await page.locator('[id^="qtd-"]').first().fill("3");
  await page.getByRole("button", { name: /emitir nfc-e/i }).click();
  await expect(page.getByRole("alert")).toContainText("indisponível");
  await page.reload();
  await page.getByRole("button", { name: "Continuar" }).click();
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("3");
});

test("alteracao local nao enviada vence mesmo com o relogio do computador atrasado", async ({ page }) => {
  await logado(page);
  const dados = { ...fx.RASCUNHOS_NFE[0].dados, itens: [{ ...fx.RASCUNHOS_NFE[0].dados.itens[0], quantidade: "7" }] };
  await page.addInitScript(([chave, valor]) => localStorage.setItem(chave, valor), [
    CHAVE_LOCAL_R1,
    JSON.stringify({ salvo_em: "2026-12-10T12:00:00Z", dados, pendente: true, base: fx.RASCUNHOS_NFE[0].atualizado_em }),
  ] as const);
  await page.goto("/emitir-nfce?rascunho=r1");
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("7");
  await expect(page.getByText(/ainda não enviadas/i)).toBeVisible();
});


// --- Configuracoes separadas de NF-e e NFC-e ---------------------------------

test("configuracoes tem ambiente proprio na NF-e e na NFC-e", async ({ page }) => {
  await logado(page);
  await page.route("**/api/empresas/mim", (route) =>
    route.request().method() === "PUT" ? json(route, fx.EMPRESA_DETALHE) : route.fallback());
  await page.goto("/editar-empresa");
  await expect(page.locator("#ambiente_nfe")).toHaveValue("producao");
  await expect(page.locator("#ambiente_nfce")).toHaveValue("homologacao");
  await page.locator("#ambiente_nfce").selectOption("producao");
  const pedido = page.waitForRequest((r) => r.url().endsWith("/api/empresas/mim") && r.method() === "PUT");
  await page.getByRole("button", { name: /salvar configurações/i }).click();
  const corpo = (await pedido).postData() ?? "";
  expect(corpo).toMatch(/name="ambiente_nfe"\r\n\r\nproducao/);
  expect(corpo).toMatch(/name="ambiente_nfce"\r\n\r\nproducao/);
  expect(corpo).toMatch(/name="ambiente"\r\n\r\nproducao/);
  await page.locator("#nfe").screenshot({ path: `${PASTA}/configuracoes-nfe-separada.png` });
  await page.locator("#nfce").screenshot({ path: `${PASTA}/configuracoes-nfce.png` });
});

test("testar conexao da NFC-e chama modelo 65", async ({ page }) => {
  await logado(page);
  await page.goto("/editar-empresa#nfce");
  const pedido = page.waitForRequest((r) => r.url().includes("/api/emissoes-nfe/sefaz/status?modelo=65"));
  await page.locator("#nfce").getByRole("button", { name: /testar conexão/i }).click();
  await pedido;
  await expect(page.locator("#nfce").getByText(/conectado/i)).toBeVisible();
});

test("emitir nfce mostra selo de homologacao", async ({ page }) => {
  await logado(page);
  await page.goto("/emitir-nfce");
  await expect(page.getByText("Homologação — sem valor fiscal")).toBeVisible();
  await page.goto("/emitir-nfe");
  await page.waitForLoadState("networkidle");
  await expect(page.getByText("Homologação — sem valor fiscal")).toHaveCount(0);
  await expect(page.locator(".cabecalho-pagina").getByText("Produção")).toBeVisible();
});

test("selo do topo mostra ambientes mistos", async ({ page }) => {
  await logado(page);
  await page.goto("/painel");
  await expect(page.locator(".barra .selo-ambiente")).toHaveText("Ambientes mistos");
  await expect(page.locator(".barra .selo-ambiente")).toHaveAttribute("title", /NFC-e: homologação/);
});

test("selo do topo mostra um so ambiente quando todos iguais", async ({ page }) => {
  await logado(page);
  await page.route("**/api/empresas/ativa", (route) => json(route, {
    cnpj: "12345678000199", razao_social: "Lavanderia Exemplo Ltda",
    ambiente: "producao", ambiente_nfe: "producao", ambiente_nfce: "producao", emite_nfse: true,
  }));
  await page.goto("/painel");
  await expect(page.locator(".barra .selo-ambiente")).toHaveText("Produção");
});

test("selo do topo ignora NF-e e NFC-e de quem so emite NFS-e", async ({ page }) => {
  await logado(page);
  await page.route("**/api/empresas/ativa", (route) => json(route, {
    cnpj: "12345678000199", razao_social: "Lavanderia Exemplo Ltda",
    ambiente: "producao", ambiente_nfe: "homologacao", ambiente_nfce: "homologacao",
    emite_nfse: true, emite_nfe: false, emite_nfce: false,
  }));
  await page.goto("/painel");
  await expect(page.locator(".barra .selo-ambiente")).toHaveText("Produção");
});

async function empresaAtiva(page: Page, emite: { emite_nfse: boolean; emite_nfe: boolean; emite_nfce: boolean }) {
  const { cnpj, razao_social, ambiente, ambiente_nfe, ambiente_nfce } = fx.EMPRESA_DETALHE;
  await page.route("**/api/empresas/ativa", (route) => json(route, { cnpj, razao_social, ambiente, ambiente_nfe, ambiente_nfce, ...emite }));
}

const abasDocumento = (page: Page) => page.getByRole("tablist", { name: "Documento" });

test("gestao de notas separa NFS-e, NF-e e NFC-e", async ({ page }) => {
  await logado(page);
  await page.goto("/notas");
  await expect(page.getByRole("heading", { level: 1, name: "Gestão de notas" })).toBeVisible();
  await expect(abasDocumento(page).getByRole("tab", { name: "NFS-e" })).toHaveAttribute("aria-selected", "true");
  await abasDocumento(page).getByRole("tab", { name: "NF-e", exact: true }).click();
  await expect(page).toHaveURL(/documento=nfe$/);
  await expect(page.getByRole("main").getByRole("link", { name: "Emitir NF-e" })).toBeVisible();
  await expect(page.locator("tbody tr")).toHaveCount(6);
  await abasDocumento(page).getByRole("tab", { name: "NFC-e" }).click();
  await expect(page).toHaveURL(/documento=nfce$/);
  await expect(page.getByRole("main").getByRole("link", { name: "Emitir NFC-e" })).toBeVisible();
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await capturar(page, "gestao-notas-nfce");
});

test("rotas antigas levam para a aba certa", async ({ page }) => {
  await logado(page);
  await page.goto("/emissoes?status=rejeitada");
  await expect(page).toHaveURL(/\/notas\?documento=nfse&status=rejeitada$/);
  await expect(page.getByRole("tab", { name: /^Rejeitadas/ })).toHaveAttribute("aria-selected", "true");
  await page.goto("/notas-nfe");
  await expect(page).toHaveURL(/\/notas\?documento=nfe$/);
  await expect(page.getByRole("main").getByRole("link", { name: "Emitir NF-e" })).toBeVisible();
});

test("situacao da NFS-e preserva o documento", async ({ page }) => {
  await logado(page);
  await page.goto("/notas?documento=nfse");
  await page.getByRole("tab", { name: /^Autorizadas/ }).click();
  await expect(page).toHaveURL(/documento=nfse/);
  await expect(page).toHaveURL(/status=autorizada/);
  await expect(abasDocumento(page).getByRole("tab", { name: "NFS-e" })).toHaveAttribute("aria-selected", "true");
});

test("abas seguem os documentos da empresa", async ({ page }) => {
  await logado(page);
  await empresaAtiva(page, { emite_nfse: true, emite_nfe: true, emite_nfce: false });
  await page.goto("/notas");
  await expect(abasDocumento(page).getByRole("tab", { name: "NF-e", exact: true })).toBeVisible();
  await expect(abasDocumento(page).getByRole("tab", { name: "NFC-e" })).toHaveCount(0);

  await empresaAtiva(page, { emite_nfse: true, emite_nfe: false, emite_nfce: false });
  await page.goto("/notas");
  await expect(page.getByRole("heading", { level: 1, name: "Gestão de notas" })).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: "Emitir nota avulsa" })).toBeVisible();
  await expect(abasDocumento(page)).toHaveCount(0);

  await empresaAtiva(page, { emite_nfse: false, emite_nfe: true, emite_nfce: false });
  await page.goto("/notas");
  await expect(page.getByRole("main").getByRole("link", { name: "Emitir NF-e" })).toBeVisible();
  await expect(page).toHaveURL(/\/notas$/);
});

test("rascunhos ficam na aba do documento", async ({ page }) => {
  await logado(page);
  await page.goto("/notas?documento=nfe");
  await page.getByRole("tab", { name: /rascunhos/i }).click();
  await expect(page.getByText("NF-e · 2 itens · R$ 120,30")).toBeVisible();
  await expect(page.getByText("NFC-e · 1 item · R$ 44,50")).toHaveCount(0);
  await abasDocumento(page).getByRole("tab", { name: "NFC-e" }).click();
  // Trocar de documento volta para "Todas"
  await expect(page.getByRole("tab", { name: /^Todas/ })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("tab", { name: /rascunhos/i }).click();
  await expect(page.getByText("NFC-e · 1 item · R$ 44,50")).toBeVisible();
  await expect(page.getByText("NF-e · 2 itens · R$ 120,30")).toHaveCount(0);
});

test("topo mostra o email do usuario", async ({ page }) => {
  await logado(page);
  await page.goto("/painel");
  const botao = page.getByRole("banner").getByRole("button", { name: /operador@exemplo\.com\.br/ });
  await expect(botao).toBeVisible();
  await expect(page.getByRole("banner")).not.toContainText(fx.USUARIO_ID);
});

async function empresaAtivaSegurada(page: Page, emite: { emite_nfse: boolean; emite_nfe: boolean; emite_nfce: boolean }) {
  let liberar!: () => void;
  const liberada = new Promise<void>((r) => { liberar = r; });
  const { cnpj, razao_social, ambiente, ambiente_nfe, ambiente_nfce } = fx.EMPRESA_DETALHE;
  await page.route("**/api/empresas/ativa", async (route) => {
    await liberada;
    await json(route, { cnpj, razao_social, ambiente, ambiente_nfe, ambiente_nfce, ...emite });
  });
  return liberar;
}

test("empresa sem NFS-e nao ve a lista de NFS-e enquanto carrega", async ({ page }) => {
  await logado(page);
  const liberar = await empresaAtivaSegurada(page, { emite_nfse: false, emite_nfe: true, emite_nfce: true });
  const pedidosNfse: string[] = [];
  page.on("request", (r) => { if (new URL(r.url()).pathname === "/api/emissoes") pedidosNfse.push(r.url()); });
  await page.goto("/notas");
  await expect(page.getByRole("heading", { level: 1, name: "Gestão de notas" })).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: "Emitir nota avulsa" })).toHaveCount(0);
  liberar();
  await expect(page.getByRole("main").getByRole("link", { name: "Emitir NF-e" })).toBeVisible();
  expect(pedidosNfse).toEqual([]);
});

test("link direto para NFC-e abre a NFC-e antes da empresa carregar", async ({ page }) => {
  await logado(page);
  const liberar = await empresaAtivaSegurada(page, { emite_nfse: true, emite_nfe: true, emite_nfce: true });
  await page.goto("/notas?documento=nfce");
  await expect(page.getByRole("main").getByRole("link", { name: "Emitir NFC-e" })).toBeVisible();
  liberar();
  await expect(abasDocumento(page).getByRole("tab", { name: "NFC-e" })).toHaveAttribute("aria-selected", "true");
});

test("falha ao carregar a empresa mostra os tres documentos", async ({ page }) => {
  await logado(page);
  await page.route("**/api/empresas/ativa", (route) => json(route, { detail: "erro" }, 500));
  await page.goto("/notas");
  await expect(abasDocumento(page).getByRole("tab")).toHaveCount(3);
  await expect(abasDocumento(page).getByRole("tab", { name: "NFS-e" })).toHaveAttribute("aria-selected", "true");
});

test("menu lateral organizado", async ({ page }) => {
  await logado(page);
  await page.goto("/painel");
  const menu = page.getByRole("navigation", { name: "Menu principal" });
  await expect(menu.getByRole("link")).toHaveText([
    "Painel", "Gestão de notas", "Monitor de NFS-e", "Pedidos de Serviço", "Importar vendas", "Clientes", "Produtos",
    "Formas de pagamento", "Configurações", "Cadastrar empresa",
  ]);
  // Telas de emissao saem do menu mas continuam na busca e marcam Gestao de notas
  await page.getByLabel("Ir para tela").fill("nfc-e");
  await expect(page.getByRole("option", { name: /Emitir NFC-e/ })).toBeVisible();
  await page.goto("/emitir-nfce");
  await expect(menu.getByRole("link", { name: "Gestão de notas" })).toHaveClass(/ativo/);
  await capturar(page, "menu-lateral");
});

test("token antigo sem email busca o email na api", async ({ page }) => {
  const [cab, corpo, ass] = fx.TOKEN_FAKE.split(".");
  const { email: _email, ...semEmail } = JSON.parse(Buffer.from(corpo, "base64url").toString());
  const tokenAntigo = [cab, Buffer.from(JSON.stringify(semEmail)).toString("base64url"), ass].join(".");
  await page.addInitScript((token) => localStorage.setItem("nfse.token", token), tokenAntigo);
  await mockarApi(page);
  await page.route("**/api/auth/eu", (route) => json(route, { id: fx.USUARIO_ID, email: "antigo@exemplo.com" }));
  await page.goto("/painel");
  await expect(page.getByRole("banner").getByRole("button", { name: /antigo@exemplo\.com/ })).toBeVisible();
  await expect(page.getByRole("banner")).not.toContainText(fx.USUARIO_ID);
});

// --- Corrigir e reenviar NF-e/NFC-e rejeitada ------------------------------

test("motivo da rejeicao aparece legivel", async ({ page }) => {
  await logado(page);
  await page.goto("/notas?documento=nfe");
  await expect(page.getByText("778: Informado NCM inexistente")).toBeVisible();
  await expect(page.locator("tbody")).not.toContainText('"codigo"');
  // texto livre (nao JSON) continua aparecendo como veio
  await expect(page.getByText(/Rejeicao 501: Prazo de cancelamento/)).toBeVisible();
});

test("corrigir nota rejeitada abre preenchida e envia PUT", async ({ page }) => {
  await logado(page);
  let corpo: { itens: Array<{ quantidade: number }>; modelo: number } | null = null;
  await page.route("**/api/emissoes-nfe/n2", (route) => {
    if (route.request().method() !== "PUT") return route.fallback();
    corpo = route.request().postDataJSON();
    return json(route, { ...fx.EMISSOES_NFE[2], status: "pendente", erros: null });
  });
  await page.goto("/notas?documento=nfe");
  await page.getByRole("row", { name: /1\/85/ }).getByRole("link", { name: "Corrigir" }).click();
  await expect(page).toHaveURL(/\/emitir-nfe\?nota=n2$/);
  await expect(page.getByRole("heading", { level: 1, name: "Corrigir NF-e 1/85" })).toBeVisible();
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("10");
  await expect(page.getByRole("textbox", { name: /valor unitário/i }).first()).toHaveValue("8.90");
  await expect(page.getByRole("button", { name: /salvar rascunho/i })).toHaveCount(0);
  await capturar(page, "corrigir-nfe");
  await page.locator('[id^="qtd-"]').first().fill("12");
  await page.getByRole("button", { name: "Reenviar NF-e" }).click();
  await expect(page).toHaveURL(/\/notas\?documento=nfe$/);
  expect(corpo!.itens[0].quantidade).toBe(12);
  expect(corpo!.modelo).toBe(55);
});

test("reenviar agora chama a api", async ({ page }) => {
  await logado(page);
  let reenviou = false;
  await page.route("**/api/emissoes-nfe/n2/reenviar", (route) => {
    reenviou = true;
    return json(route, { ...fx.EMISSOES_NFE[2], status: "pendente", erros: null });
  });
  await page.goto("/notas?documento=nfe");
  await page.getByRole("row", { name: /1\/85/ }).getByRole("button", { name: "Ações" }).click();
  await page.getByRole("menuitem", { name: "Reenviar agora" }).click();
  await expect.poll(() => reenviou).toBe(true);
});

test("nota denegada nao oferece corrigir", async ({ page }) => {
  await logado(page);
  await page.goto("/notas?documento=nfe");
  const linha = page.getByRole("row", { name: /1\/82/ });
  await expect(linha.getByText(/301: Uso Denegado/)).toBeVisible();
  await expect(linha.getByRole("link", { name: "Corrigir" })).toHaveCount(0);
  await expect(linha.getByRole("button", { name: "Ações" })).toHaveCount(0);
});

test("nota com envio sem resposta so oferece reenviar", async ({ page }) => {
  await logado(page);
  const incerta = {
    ...fx.EMISSOES_NFE[2], chave_acesso: "15261112345678000199550010000000851000000851",
    erros: '[{"codigo": "TRANSPORTE", "titulo": "timeout ao falar com a SEFAZ"}]',
  };
  await page.route("**/api/emissoes-nfe", (route) => json(route, [incerta]));
  await page.goto("/notas?documento=nfe");
  const linha = page.getByRole("row", { name: /1\/85/ });
  await expect(linha.getByText(/TRANSPORTE: timeout/)).toBeVisible();
  await expect(linha.getByRole("link", { name: "Corrigir" })).toHaveCount(0);
  await linha.getByRole("button", { name: "Ações" }).click();
  await expect(page.getByRole("menuitem", { name: "Reenviar agora" })).toBeVisible();
});

test("sair da correcao para emitir nota nova limpa o formulario", async ({ page }) => {
  await logado(page);
  await page.goto("/emitir-nfe?nota=n2");
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("10");
  await page.getByLabel("Ir para tela").fill("Emitir NF-e");
  await page.getByRole("option", { name: /Emitir NF-e/ }).click();
  await expect(page).toHaveURL(/\/emitir-nfe$/);
  await expect(page.getByRole("heading", { level: 1, name: "Emitir NF-e" })).toBeVisible();
  await expect(page.locator('[id^="qtd-"]').first()).toHaveValue("1");
  await expect(page.getByRole("button", { name: /salvar rascunho/i })).toBeVisible();
});
