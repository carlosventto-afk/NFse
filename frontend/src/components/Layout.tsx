import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Building2, ChevronDown, ClipboardList, ChevronsLeft, ChevronsRight, CreditCard, FilePlus2, FileText, Inbox, LayoutDashboard,
  Menu, PackageCheck, PackagePlus, Radar, Receipt, Search, Settings, Tag, Upload, Users, type LucideIcon,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { obterEmpresaAtiva } from "../api/empresas";
import { obterUsuarioLogado } from "../api/auth";
import { EVENTO_PEDIDOS, listarPedidos } from "../api/pedidosServico";
import { ambientesPorDocumento, nomeAmbiente } from "../lib/ambiente";
import type { EmpresaAtiva } from "../api/types";
import { normalizar } from "../lib/texto";
import LogoVTR from "./LogoVTR";
import SeletorEmpresa from "./SeletorEmpresa";

interface ItemNav {
  to: string;
  label: string;
  icone: LucideIcon;
  // termos extras para a busca de telas na barra superior
  termos?: string;
  // outras telas que pertencem a este item (ficam marcadas nele no menu)
  inclui?: string[];
  // so o admin da empresa usa a tela (a API recusa os demais)
  soAdmin?: boolean;
}

// Grupos separados por filete, sem rotulo: Painel; notas; cadastros;
// empresa.
const GRUPOS_NAV: ItemNav[][] = [
  [
    { to: "/painel", label: "Painel", icone: LayoutDashboard, termos: "dashboard resumo inicio" },
  ],
  [
    {
      to: "/notas", label: "Gestão de notas", icone: FileText,
      termos: "emissoes notas nfse nfe nfce danfe cupom rascunho lista rejeitadas autorizadas",
      inclui: ["/emissao-avulsa", "/emitir-nfe", "/emitir-nfce"],
    },
    {
      to: "/monitor-nfse", label: "Monitor de NFS-e", icone: Radar,
      termos: "tomadas recebidas emitidas governo nacional adn conferencia",
    },
    {
      to: "/pedidos-servico", label: "Pedidos de Serviço", icone: ClipboardList,
      termos: "stone vendas aprovar pedido fila",
    },
    { to: "/importar-csv", label: "Importar vendas", icone: Upload, termos: "stone planilha csv xlsx relatorio" },
  ],
  [
    { to: "/clientes", label: "Clientes", icone: Users, termos: "tomador cadastro" },
    { to: "/produtos", label: "Produtos", icone: Tag, termos: "ncm cfop combustivel anp" },
    { to: "/formas-pagamento", label: "Formas de pagamento", icone: CreditCard, termos: "cartao pix dinheiro credito debito bandeira tpag" },
  ],
  [
    { to: "/documentos-entrada", label: "Notas de entrada", icone: Inbox, termos: "nfe cte recebidas xml fornecedor ciencia operacao distribuicao", soAdmin: true },
    { to: "/nfstock", label: "NFstock", icone: PackageCheck, termos: "alterdata integracao envio token xml contador", soAdmin: true },
    { to: "/editar-empresa", label: "Configurações", icone: Settings, termos: "empresa certificado numeracao serie" },
    { to: "/cadastro-empresa", label: "Cadastrar empresa", icone: Building2, termos: "nova empresa cnpj" },
  ],
];

// Fora do menu (os botoes ficam na Gestao de notas), mas achaveis pela busca.
const SO_NA_BUSCA: ItemNav[] = [
  { to: "/emissao-avulsa", label: "Emitir nota avulsa", icone: FilePlus2, termos: "nova nfse manual emissao" },
  { to: "/emitir-nfe", label: "Emitir NF-e", icone: PackagePlus, termos: "mercadoria nova" },
  { to: "/emitir-nfce", label: "Emitir NFC-e", icone: Receipt, termos: "cupom consumidor balcao" },
];

const TODOS_ITENS = [...GRUPOS_NAV.flat(), ...SO_NA_BUSCA];
const CHAVE_RECOLHIDA = "nfse.menuRecolhido";

function BuscaTelas({ ehAdmin }: { ehAdmin: boolean }) {
  const navegar = useNavigate();
  const campo = useRef<HTMLInputElement>(null);
  const [termo, setTermo] = useState("");
  const [aberta, setAberta] = useState(false);
  const [destaque, setDestaque] = useState(0);

  const resultados = useMemo(() => {
    const busca = normalizar(termo.trim());
    const permitidos = TODOS_ITENS.filter((item) => ehAdmin || !item.soAdmin);
    if (!busca) return permitidos;
    return permitidos.filter((item) => normalizar(`${item.label} ${item.termos ?? ""}`).includes(busca));
  }, [termo, ehAdmin]);

  // "/" leva o foco pra busca, como nos ERPs de mercado -- menos quando a
  // pessoa ja esta digitando em algum campo.
  useEffect(() => {
    function aoTeclar(evento: globalThis.KeyboardEvent) {
      const alvo = evento.target as HTMLElement;
      const digitando = alvo.closest("input, textarea, select, [contenteditable]");
      if (evento.key === "/" && !digitando) {
        evento.preventDefault();
        campo.current?.focus();
      }
    }
    window.addEventListener("keydown", aoTeclar);
    return () => window.removeEventListener("keydown", aoTeclar);
  }, []);

  function ir(item: ItemNav) {
    navegar(item.to);
    setTermo("");
    setAberta(false);
    campo.current?.blur();
  }

  function aoTeclarNoCampo(evento: KeyboardEvent<HTMLInputElement>) {
    if (evento.key === "ArrowDown") {
      evento.preventDefault();
      setDestaque((d) => Math.min(d + 1, resultados.length - 1));
    } else if (evento.key === "ArrowUp") {
      evento.preventDefault();
      setDestaque((d) => Math.max(d - 1, 0));
    } else if (evento.key === "Enter" && resultados[destaque]) {
      ir(resultados[destaque]);
    } else if (evento.key === "Escape") {
      setAberta(false);
      campo.current?.blur();
    }
  }

  return (
    <div className="barra-busca">
      <Search size={16} className="icone-busca" aria-hidden="true" />
      <input
        ref={campo}
        type="search"
        placeholder="Ir para tela   ( / )"
        aria-label="Ir para tela"
        role="combobox"
        aria-expanded={aberta}
        aria-controls="busca-telas-lista"
        value={termo}
        onChange={(e) => { setTermo(e.target.value); setDestaque(0); setAberta(true); }}
        onFocus={() => setAberta(true)}
        onBlur={() => setTimeout(() => setAberta(false), 120)}
        onKeyDown={aoTeclarNoCampo}
      />
      {aberta && (
        <ul className="barra-busca-lista" id="busca-telas-lista" role="listbox">
          {resultados.length === 0 && <li className="barra-busca-vazio">Nenhuma tela com “{termo}”.</li>}
          {resultados.map((item, i) => {
            const Icone = item.icone;
            return (
              <li key={item.to}>
                <a
                  href={item.to}
                  role="option"
                  aria-selected={i === destaque}
                  onMouseDown={(e) => { e.preventDefault(); ir(item); }}
                  onMouseEnter={() => setDestaque(i)}
                >
                  <Icone size={16} aria-hidden="true" />
                  {item.label}
                </a>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export default function Layout() {
  const { payload, empresas, logout } = useAuth();
  const navegar = useNavigate();
  const local = useLocation();
  const ehAdmin = empresas.find((e) => e.empresa_id === payload?.empresa_id)?.papel === "admin";
  const [menuAberto, setMenuAberto] = useState(false);
  const [menuUsuario, setMenuUsuario] = useState(false);
  const [empresa, setEmpresa] = useState<EmpresaAtiva | null>(null);
  const [recolhido, setRecolhido] = useState(() => {
    try {
      return localStorage.getItem(CHAVE_RECOLHIDA) === "1";
    } catch {
      return false;
    }
  });

  // Contador de pedidos aguardando aprovação no item do menu; a tela de pedidos
  // avisa por evento quando a fila muda.
  const [pedidosAguardando, setPedidosAguardando] = useState(0);
  useEffect(() => {
    if (!payload?.empresa_id) return;
    let cancelado = false;
    const atualizar = () => {
      listarPedidos("aguardando")
        .then((l) => { if (!cancelado) setPedidosAguardando(l.length); })
        .catch(() => {});
    };
    atualizar();
    window.addEventListener(EVENTO_PEDIDOS, atualizar);
    return () => { cancelado = true; window.removeEventListener(EVENTO_PEDIDOS, atualizar); };
  }, [payload?.empresa_id]);

  const empresaAtiva = empresas.find((e) => e.empresa_id === payload?.empresa_id);

  // Razao social e ambiente vem de /empresas/ativa (aberto a operador) -- o
  // token so traz o id.
  useEffect(() => {
    // Nunca deixa o nome ou o ambiente da empresa anterior na barra.
    setEmpresa(null);
    if (!payload?.empresa_id) return;
    let cancelado = false;
    obterEmpresaAtiva()
      .then((dados) => { if (!cancelado) setEmpresa(dados); })
      .catch(() => { if (!cancelado) setEmpresa(null); });
    return () => { cancelado = true; };
  }, [payload?.empresa_id]);

  // Tokens anteriores ao campo `email` so trazem o id: busca o e-mail na API
  // em vez de mostrar o id na barra.
  const [emailApi, setEmailApi] = useState<string | null>(null);
  useEffect(() => {
    if (!payload || payload.email) return;
    let cancelado = false;
    obterUsuarioLogado()
      .then((eu) => { if (!cancelado) setEmailApi(eu.email); })
      .catch(() => {});
    return () => { cancelado = true; };
  }, [payload?.sub, payload?.email]);
  const emailUsuario = payload?.email ?? emailApi ?? "Minha conta";

  useEffect(() => { setMenuAberto(false); setMenuUsuario(false); }, [local.pathname]);

  function sair() {
    logout();
    navegar("/login");
  }

  function alternarRecolhido() {
    setRecolhido((atual) => {
      const novo = !atual;
      try {
        localStorage.setItem(CHAVE_RECOLHIDA, novo ? "1" : "0");
      } catch {
        // localStorage indisponivel (modo privado etc.) -- preferencia so nao persiste
      }
      return novo;
    });
  }

  const cnpj = empresa?.cnpj ?? empresaAtiva?.cnpj;
  // Cada documento tem o seu ambiente: um selo só quando todos coincidem,
  // "Ambientes mistos" (com o detalhe no title) quando não.
  const ambientes = empresa ? ambientesPorDocumento(empresa) : [];
  const unicos = new Set(ambientes.map(([, amb]) => amb));
  const misto = unicos.size > 1;
  const producao = !misto && unicos.has("producao");
  const detalheAmbientes = ambientes.map(([doc, amb]) => `${doc}: ${nomeAmbiente(amb).toLowerCase()}`).join(" · ");

  return (
    <div className={`shell${menuAberto ? " menu-aberto" : ""}${recolhido ? " menu-recolhido" : ""}`}>
      <header className="barra">
        <button
          className="btn-menu"
          onClick={() => setMenuAberto((v) => !v)}
          aria-label={menuAberto ? "Fechar menu" : "Abrir menu"}
          aria-expanded={menuAberto}
        >
          <Menu size={20} />
        </button>
        <Link to="/painel" className="barra-marca">
          <LogoVTR variante="contorno" tamanho={26} />
          <span className="marca-nome"><span className="wordmark">VTR</span> NFS-e</span>
        </Link>

        <BuscaTelas ehAdmin={ehAdmin} />

        <div className="barra-direita">
          <SeletorEmpresa nome={empresa?.razao_social ?? empresaAtiva?.razao_social} cnpj={cnpj} />
          {empresa && (
            <div className="barra-segmento">
              <span
                className={`selo-ambiente${producao ? "" : " homologacao"}`}
                title={misto
                  ? detalheAmbientes
                  : producao ? "Notas emitidas aqui tem valor fiscal" : "Ambiente de testes: notas sem valor fiscal"}
              >
                {misto ? "Ambientes mistos" : producao ? "Produção" : "Homologação"}
              </span>
            </div>
          )}
          <div className="menu-usuario">
            <button
              className="barra-segmento"
              onClick={() => setMenuUsuario((v) => !v)}
              aria-expanded={menuUsuario}
              aria-haspopup="menu"
            >
              <span className="barra-email">{emailUsuario}</span>
              <ChevronDown size={16} aria-hidden="true" />
            </button>
            {menuUsuario && (
              <div className="menu-usuario-painel" role="menu">
                <p>{emailUsuario}</p>
                {payload?.eh_admin_plataforma && (
                  <button role="menuitem" onClick={() => navegar("/admin-plataforma")}>Administrar plataforma</button>
                )}
                <button role="menuitem" onClick={sair}>Sair</button>
              </div>
            )}
          </div>
        </div>
      </header>

      <nav className="menu" aria-label="Menu principal">
        {GRUPOS_NAV.map((grupo, i) => (
          <div className="menu-grupo" key={i}>
            {grupo.filter((item) => ehAdmin || !item.soAdmin).map((item) => {
              const Icone = item.icone;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) => {
                    const ativo = isActive || (item.inclui ?? []).includes(local.pathname);
                    return `nav-item${ativo ? " ativo" : ""}`;
                  }}
                  title={recolhido ? item.label : undefined}
                >
                  <Icone size={18} strokeWidth={1.75} aria-hidden="true" />
                  <span className="nav-texto">{item.label}</span>
                  {item.to === "/pedidos-servico" && pedidosAguardando > 0 && (
                    <span className="aba-contagem alerta" aria-label={`${pedidosAguardando} aguardando`}>{pedidosAguardando}</span>
                  )}
                </NavLink>
              );
            })}
          </div>
        ))}
        <div className="menu-rodape">
          <button
            className="btn-recolher"
            onClick={alternarRecolhido}
            aria-label={recolhido ? "Expandir menu" : "Recolher menu"}
            title={recolhido ? "Expandir menu" : "Recolher menu"}
          >
            {recolhido ? <ChevronsRight size={18} /> : <ChevronsLeft size={18} />}
            <span className="nav-texto">Recolher menu</span>
          </button>
        </div>
      </nav>
      <div className="menu-fundo" onClick={() => setMenuAberto(false)} />

      <div className="conteudo">
        {/* key: trocar de empresa remonta a tela, sem sobrar dado da anterior */}
        <main key={payload?.empresa_id ?? "sem-empresa"}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
