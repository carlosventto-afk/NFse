import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Check, ChevronDown, Search } from "lucide-react";
import { listarTodasEmpresas } from "../api/empresas";
import { useAuth } from "../context/AuthContext";
import { formatarDocumento } from "../lib/formato";
import { normalizar } from "../lib/texto";

interface Opcao {
  id: string;
  cnpj: string;
  nome: string;
}

/** Empresa ativa na barra superior. Com mais de uma opcao vira um menu com
 * busca que troca de empresa sem sair da tela. O admin da plataforma ve todas
 * as empresas cadastradas, como na tela de administracao; os demais, so as
 * que estao vinculadas a eles. */
export default function SeletorEmpresa({ nome, cnpj }: { nome?: string | null; cnpj?: string }) {
  const { payload, empresas, trocarEmpresa } = useAuth();
  const navegar = useNavigate();
  const { pathname } = useLocation();
  const raiz = useRef<HTMLDivElement>(null);
  const botao = useRef<HTMLButtonElement>(null);
  const lista = useRef<HTMLUListElement>(null);
  const [aberto, setAberto] = useState(false);
  const [busca, setBusca] = useState("");
  const [destaque, setDestaque] = useState(0);
  const [todas, setTodas] = useState<Opcao[] | null>(null);
  const [trocando, setTrocando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  const ehAdmin = !!payload?.eh_admin_plataforma;
  const podeTrocar = ehAdmin || empresas.length > 1;

  // A cada abertura: uma empresa cadastrada ha pouco ja aparece.
  useEffect(() => {
    if (!aberto || !ehAdmin) return;
    let cancelado = false;
    listarTodasEmpresas()
      .then((dados) => {
        if (!cancelado) setTodas(dados.map((e) => ({ id: e.id, cnpj: e.cnpj, nome: e.razao_social ?? "Sem razão social" })));
      })
      .catch((e) => { if (!cancelado) setErro(e instanceof Error ? e.message : "Não foi possível listar as empresas"); });
    return () => { cancelado = true; };
  }, [aberto, ehAdmin]);

  useEffect(() => {
    if (!aberto) return;
    function aoClicarFora(evento: MouseEvent) {
      if (!raiz.current?.contains(evento.target as Node)) setAberto(false);
    }
    document.addEventListener("mousedown", aoClicarFora);
    return () => document.removeEventListener("mousedown", aoClicarFora);
  }, [aberto]);

  const opcoes = useMemo(() => {
    const base = ehAdmin
      ? todas ?? []
      : empresas.map((e) => ({ id: e.empresa_id, cnpj: e.cnpj, nome: e.razao_social ?? "Sem razão social" }));
    const termo = normalizar(busca.trim());
    const digitos = busca.replace(/\D/g, "");
    return base
      .filter((e) => !termo || normalizar(e.nome).includes(termo) || (!!digitos && e.cnpj.includes(digitos)))
      .sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));
  }, [ehAdmin, todas, empresas, busca]);

  useEffect(() => {
    if (aberto) lista.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [aberto, destaque]);

  const rotulo = (
    <span className="barra-empresa">
      <strong>{nome ?? (cnpj ? "Empresa" : "Escolher empresa")}</strong>
      {cnpj && <span>{formatarDocumento(cnpj)}</span>}
    </span>
  );

  if (!podeTrocar) return cnpj ? <div className="barra-segmento">{rotulo}</div> : null;

  function alternar() {
    setBusca("");
    setDestaque(0);
    setErro(null);
    setAberto((v) => !v);
  }

  function fechar() {
    setAberto(false);
    botao.current?.focus();
  }

  async function escolher(opcao: Opcao) {
    if (trocando) return;
    if (opcao.id === payload?.empresa_id) return fechar();
    setErro(null);
    setTrocando(true);
    try {
      await trocarEmpresa(opcao.id);
      // Continua na mesma tela, sem os parametros: filtros e ids de nota ou
      // rascunho sao da empresa anterior.
      navegar(pathname, { replace: true });
      fechar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível trocar de empresa");
    } finally {
      setTrocando(false);
    }
  }

  function aoTeclar(evento: KeyboardEvent<HTMLInputElement>) {
    if (evento.key === "ArrowDown") {
      evento.preventDefault();
      setDestaque((d) => Math.max(0, Math.min(d + 1, opcoes.length - 1)));
    } else if (evento.key === "ArrowUp") {
      evento.preventDefault();
      setDestaque((d) => Math.max(d - 1, 0));
    } else if (evento.key === "Enter" && opcoes[destaque]) {
      evento.preventDefault();
      escolher(opcoes[destaque]);
    } else if (evento.key === "Escape") {
      evento.preventDefault();
      fechar();
    } else if (evento.key === "Tab") {
      setAberto(false);
    }
  }

  const carregando = ehAdmin && todas === null && !erro;

  return (
    <div className="seletor-empresa" ref={raiz}>
      <button
        ref={botao}
        className="barra-segmento"
        onClick={alternar}
        title="Trocar de empresa"
        aria-haspopup="listbox"
        aria-expanded={aberto}
      >
        {rotulo}
        <ChevronDown size={16} aria-hidden="true" />
      </button>
      {aberto && (
        <div className="seletor-empresa-painel">
          <div className="seletor-empresa-busca">
            <Search size={16} aria-hidden="true" />
            <input
              autoFocus
              type="search"
              placeholder="Buscar por nome ou CNPJ"
              aria-label="Buscar empresa"
              role="combobox"
              aria-expanded="true"
              aria-controls="seletor-empresa-lista"
              aria-activedescendant={opcoes[destaque] ? `empresa-${opcoes[destaque].id}` : undefined}
              value={busca}
              onChange={(e) => { setBusca(e.target.value); setDestaque(0); }}
              onKeyDown={aoTeclar}
            />
          </div>
          {erro && <p className="erro" role="alert">{erro}</p>}
          {carregando && <p className="seletor-empresa-aviso">Carregando empresas…</p>}
          {!carregando && !erro && opcoes.length === 0 && (
            <p className="seletor-empresa-aviso">Nenhuma empresa encontrada.</p>
          )}
          <ul id="seletor-empresa-lista" role="listbox" aria-label="Empresas" aria-busy={trocando} ref={lista}>
            {opcoes.map((opcao, i) => (
              <li
                key={opcao.id}
                id={`empresa-${opcao.id}`}
                role="option"
                aria-selected={i === destaque}
                aria-current={opcao.id === payload?.empresa_id || undefined}
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => setDestaque(i)}
                onClick={() => escolher(opcao)}
              >
                <span>
                  <strong>{opcao.nome}</strong>
                  <span>{formatarDocumento(opcao.cnpj)}</span>
                </span>
                {opcao.id === payload?.empresa_id && <Check size={16} aria-label="Empresa atual" />}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
