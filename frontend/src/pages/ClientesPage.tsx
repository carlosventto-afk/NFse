import { useEffect, useMemo, useState, type FormEvent, type InputHTMLAttributes } from "react";
import { Plus, Search } from "lucide-react";
import { atualizarCliente, criarCliente, listarClientes } from "../api/clientes";
import type { Cliente, ClienteForm } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import CampoMunicipio from "../components/CampoMunicipio";
import PainelLateral from "../components/PainelLateral";
import { formatarDocumento, plural } from "../lib/formato";

const VAZIO: ClienteForm = {
  cpf_cnpj: "", nome: "", email: "", telefone: "", inscricao_estadual: "",
  inscricao_municipal: "", logradouro: "", numero: "", complemento: "",
  bairro: "", municipio_ibge: "", uf: "", cep: "",
};

type Aba = "ativos" | "inativos" | "todos";

function normalizarForm(dados: ClienteForm): ClienteForm {
  const limpo = { ...dados } as unknown as Record<string, string | boolean | null | undefined>;
  Object.keys(limpo).forEach((chave) => {
    if (limpo[chave] === "") {
      limpo[chave] = null;
    }
  });
  return limpo as unknown as ClienteForm;
}

function semAcento(texto: string): string {
  return texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

export default function ClientesPage() {
  const [clientes, setClientes] = useState<Cliente[]>([]);
  const [aberto, setAberto] = useState(false);
  const [editando, setEditando] = useState<Cliente | null>(null);
  const [form, setForm] = useState<ClienteForm>(VAZIO);
  const [erro, setErro] = useState<string | null>(null);
  const [salvando, setSalvando] = useState(false);
  const [carregando, setCarregando] = useState(true);
  const [aba, setAba] = useState<Aba>("ativos");
  const [busca, setBusca] = useState("");

  async function carregar() {
    setCarregando(true);
    try {
      setClientes(await listarClientes());
    } finally {
      setCarregando(false);
    }
  }

  useEffect(() => {
    carregar();
  }, []);

  const contagem = useMemo(() => ({
    ativos: clientes.filter((c) => c.ativo).length,
    inativos: clientes.filter((c) => !c.ativo).length,
    todos: clientes.length,
  }), [clientes]);

  const visiveis = useMemo(() => {
    const termo = semAcento(busca.trim());
    const digitos = busca.replace(/\D/g, "");
    return clientes
      .filter((c) => (aba === "todos" ? true : aba === "ativos" ? c.ativo : !c.ativo))
      .filter((c) => {
        if (!termo) return true;
        if (semAcento(c.nome).includes(termo)) return true;
        if (c.email && semAcento(c.email).includes(termo)) return true;
        return digitos.length > 0 && (c.cpf_cnpj ?? "").includes(digitos);
      });
  }, [clientes, aba, busca]);

  function abrirEdicao(cliente: Cliente) {
    const { id: _id, ...resto } = cliente;
    setEditando(cliente);
    setForm(resto);
    setErro(null);
    setAberto(true);
  }

  function abrirNovo() {
    setEditando(null);
    setForm(VAZIO);
    setErro(null);
    setAberto(true);
  }

  function fechar() {
    setAberto(false);
    setEditando(null);
  }

  function atualizarCampo(campo: keyof ClienteForm, valor: string) {
    setForm((atual) => ({ ...atual, [campo]: valor }));
  }

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    setErro(null);
    setSalvando(true);
    try {
      if (editando) {
        await atualizarCliente(editando.id, { ...normalizarForm(form), ativo: editando.ativo });
      } else {
        await criarCliente(normalizarForm(form));
      }
      fechar();
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar o cliente");
    } finally {
      setSalvando(false);
    }
  }

  async function alternarAtivo(cliente: Cliente) {
    const { id, ...resto } = cliente;
    await atualizarCliente(id, { ...resto, ativo: !cliente.ativo });
    await carregar();
  }

  function campo(id: keyof ClienteForm, rotulo: string, extra: InputHTMLAttributes<HTMLInputElement> = {}, largo = false) {
    return (
      <div className={`form-linha${largo ? " campo-largo" : ""}`}>
        <label htmlFor={id}>{rotulo}</label>
        <input id={id} value={(form[id] as string | null) ?? ""} onChange={(e) => atualizarCampo(id, e.target.value)} {...extra} />
      </div>
    );
  }

  return (
    <div>
      <CabecalhoPagina
        titulo="Clientes"
        acoes={<button onClick={abrirNovo}><Plus size={16} aria-hidden="true" />Novo cliente</button>}
      />

      <div className="painel-tabela">
        <div className="abas" role="tablist" aria-label="Filtrar clientes">
          {([["ativos", "Ativos"], ["inativos", "Inativos"], ["todos", "Todos"]] as const).map(([chave, rotulo]) => (
            <button key={chave} role="tab" className="aba" aria-selected={aba === chave} onClick={() => setAba(chave)}>
              {rotulo}<span className="aba-contagem">{contagem[chave]}</span>
            </button>
          ))}
        </div>
        <div className="barra-grade">
          <div className="busca-grade">
            <Search size={15} aria-hidden="true" />
            <input
              type="search"
              placeholder="Buscar por nome, e-mail ou documento"
              aria-label="Buscar cliente"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
            />
          </div>
        </div>

        {carregando && clientes.length === 0 ? (
          <div className="grade-vazia">Carregando clientes…</div>
        ) : visiveis.length === 0 ? (
          <div className="grade-vazia">
            <strong>{busca ? `Nenhum cliente com “${busca}”.` : "Nenhum cliente aqui."}</strong>
            <button className="link-acao" onClick={abrirNovo}>Cadastrar um cliente</button>
          </div>
        ) : (
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>Nome</th><th>CPF/CNPJ</th><th>E-mail</th><th>UF</th><th>Situação</th>
                  <th className="col-acoes"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((cliente) => (
                  <tr key={cliente.id}>
                    <td>
                      <button className="link-acao" onClick={() => abrirEdicao(cliente)}>{cliente.nome}</button>
                    </td>
                    <td className="num">{formatarDocumento(cliente.cpf_cnpj)}</td>
                    <td className="col-secundaria">{cliente.email ?? "—"}</td>
                    <td className="col-secundaria">{cliente.uf ?? "—"}</td>
                    <td>
                      <span className={`pilula ${cliente.ativo ? "autorizada" : "cancelada"}`}>
                        {cliente.ativo ? "Ativo" : "Inativo"}
                      </span>
                    </td>
                    <td className="col-acoes">
                      <div className="celula-acoes">
                        <button className="secundario" onClick={() => abrirEdicao(cliente)}>Editar</button>
                        <button className={cliente.ativo ? "acao-texto perigo" : "acao-texto"} onClick={() => alternarAtivo(cliente)}>
                          {cliente.ativo ? "Inativar" : "Reativar"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="rodape-grade">
          <span><strong>{plural(visiveis.length, "cliente", "clientes")}</strong></span>
        </div>
      </div>

      {aberto && (
        <PainelLateral
          titulo={editando ? editando.nome : "Novo cliente"}
          subtitulo={editando ? "Editar cadastro" : "O tomador que aparece na nota"}
          aoFechar={fechar}
          aoEnviar={salvar}
          rodape={
            <>
              <button type="submit" disabled={salvando}>{salvando ? "Salvando…" : editando ? "Salvar alterações" : "Criar cliente"}</button>
              <button type="button" className="secundario" onClick={fechar}>Cancelar</button>
              {erro && <span className="erro" role="alert">{erro}</span>}
            </>
          }
        >
          <section className="grupo-campos">
            <h3>Identificação</h3>
            <div className="grade-campos">
              {campo("nome", "Nome ou razão social", { required: true }, true)}
              {campo("cpf_cnpj", "CPF ou CNPJ", { inputMode: "numeric" })}
              {campo("telefone", "Telefone", { inputMode: "tel" })}
              {campo("email", "E-mail", { type: "email" }, true)}
              {campo("inscricao_estadual", "Inscrição estadual")}
              {campo("inscricao_municipal", "Inscrição municipal")}
            </div>
          </section>
          <section className="grupo-campos">
            <h3>Endereço</h3>
            <span className="ajuda">
              Opcional na NFS-e. Na NF-e é obrigatório: logradouro, número, bairro e município.
            </span>
            <div className="grade-campos">
              {campo("logradouro", "Logradouro", {}, true)}
              {campo("numero", "Número")}
              {campo("complemento", "Complemento")}
              {campo("bairro", "Bairro")}
              {campo("cep", "CEP", { inputMode: "numeric", maxLength: 8 })}
              <CampoMunicipio
                id="municipio_ibge" rotulo="Município" codigo={form.municipio_ibge ?? ""}
                aoEscolher={(m) => setForm((atual) => ({
                  ...atual, municipio_ibge: m?.codigo ?? "", uf: m?.uf ?? "",
                }))}
              />
            </div>
          </section>
        </PainelLateral>
      )}
    </div>
  );
}
