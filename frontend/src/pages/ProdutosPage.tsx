import { useEffect, useState, type FormEvent } from "react";
import { atualizarProduto, criarProduto, listarProdutos } from "../api/produtos";
import type { Produto, ProdutoForm } from "../api/types";

const VAZIO: ProdutoForm = {
  codigo_interno: "", descricao: "", ncm: "", cfop_padrao: "", unidade: "",
  cst_icms: "", csosn_icms: "", valor_unitario_padrao: "", eh_substituicao_tributaria: false,
};

function normalizar(dados: ProdutoForm): ProdutoForm {
  return {
    ...dados,
    cst_icms: dados.cst_icms?.trim() || null,
    csosn_icms: dados.csosn_icms?.trim() || null,
    valor_unitario_padrao: dados.valor_unitario_padrao?.toString().trim() || null,
  };
}

export default function ProdutosPage() {
  const [produtos, setProdutos] = useState<Produto[]>([]);
  const [editando, setEditando] = useState<Produto | null>(null);
  const [form, setForm] = useState<ProdutoForm>(VAZIO);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(true);

  async function carregar() {
    setCarregando(true);
    const lista = await listarProdutos();
    setProdutos(lista);
    setCarregando(false);
  }

  useEffect(() => {
    carregar();
  }, []);

  function iniciarEdicao(produto: Produto) {
    setEditando(produto);
    const { id: _id, ativo: _ativo, ...resto } = produto;
    setForm(resto);
  }

  function iniciarNovo() {
    setEditando(null);
    setForm(VAZIO);
  }

  function atualizarCampo<K extends keyof ProdutoForm>(campo: K, valor: ProdutoForm[K]) {
    setForm((atual) => ({ ...atual, [campo]: valor }));
  }

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    setErro(null);
    try {
      if (editando) {
        await atualizarProduto(editando.id, { ...normalizar(form), ativo: editando.ativo });
      } else {
        await criarProduto(normalizar(form));
      }
      iniciarNovo();
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar o produto");
    }
  }

  async function alternarAtivo(produto: Produto) {
    const { id, ...resto } = produto;
    await atualizarProduto(id, { ...resto, ativo: !produto.ativo });
    await carregar();
  }

  return (
    <div>
      <h1>Produtos</h1>
      <p className="ajuda">
        Cadastro usado pela NF-e: define NCM, CFOP e a tributação de ICMS padrão de cada item.
        Um produto inativo continua nas notas já emitidas, mas sai da lista de escolha na emissão.
      </p>

      <form onSubmit={salvar} className="cartao" style={{ margin: 0, marginBottom: "1.5rem", maxWidth: "620px" }}>
        <h2>{editando ? `Editando ${editando.descricao}` : "Novo produto"}</h2>
        <div className="linha-campos">
          <div className="form-linha">
            <label htmlFor="codigo_interno">Código interno</label>
            <input
              id="codigo_interno" required value={form.codigo_interno}
              onChange={(e) => atualizarCampo("codigo_interno", e.target.value)}
            />
          </div>
          <div className="form-linha">
            <label htmlFor="unidade">Unidade</label>
            <input
              id="unidade" required placeholder="UN, KG, CX..." value={form.unidade}
              onChange={(e) => atualizarCampo("unidade", e.target.value)}
            />
          </div>
        </div>
        <div className="form-linha">
          <label htmlFor="descricao">Descrição</label>
          <input
            id="descricao" required value={form.descricao}
            onChange={(e) => atualizarCampo("descricao", e.target.value)}
          />
        </div>
        <div className="linha-campos">
          <div className="form-linha">
            <label htmlFor="ncm">NCM</label>
            <input
              id="ncm" required maxLength={8} value={form.ncm}
              onChange={(e) => atualizarCampo("ncm", e.target.value)}
            />
          </div>
          <div className="form-linha">
            <label htmlFor="cfop_padrao">CFOP padrão</label>
            <input
              id="cfop_padrao" required maxLength={4} value={form.cfop_padrao}
              onChange={(e) => atualizarCampo("cfop_padrao", e.target.value)}
            />
          </div>
        </div>
        <div className="form-linha">
          <label htmlFor="valor_unitario_padrao">Valor unitário padrão (opcional)</label>
          <input
            id="valor_unitario_padrao" inputMode="decimal" value={form.valor_unitario_padrao ?? ""}
            onChange={(e) => atualizarCampo("valor_unitario_padrao", e.target.value)}
          />
          <span className="ajuda">Sem valor aqui, a emissão exige informar o preço item a item.</span>
        </div>
        <div className="linha-campos">
          <div className="form-linha">
            <label htmlFor="cst_icms">CST ICMS (regime normal)</label>
            <input
              id="cst_icms" maxLength={3} value={form.cst_icms ?? ""}
              onChange={(e) => atualizarCampo("cst_icms", e.target.value)}
            />
          </div>
          <div className="form-linha">
            <label htmlFor="csosn_icms">CSOSN ICMS (Simples Nacional)</label>
            <input
              id="csosn_icms" maxLength={3} value={form.csosn_icms ?? ""}
              onChange={(e) => atualizarCampo("csosn_icms", e.target.value)}
            />
          </div>
        </div>
        <span className="ajuda">Preencha apenas um dos dois, de acordo com o regime da empresa.</span>
        <label className="linha-checkbox" style={{ marginTop: "0.75rem" }}>
          <input
            type="checkbox" checked={form.eh_substituicao_tributaria}
            onChange={(e) => atualizarCampo("eh_substituicao_tributaria", e.target.checked)}
          />
          Produto sujeito a substituição tributária
        </label>
        {erro && <p className="erro">{erro}</p>}
        <div className="botoes" style={{ marginTop: "1rem" }}>
          <button type="submit">{editando ? "Salvar alterações" : "Criar produto"}</button>
          {editando && <button type="button" className="secundario" onClick={iniciarNovo}>Cancelar edição</button>}
        </div>
      </form>

      {carregando ? (
        <p>Carregando...</p>
      ) : (
        <div className="painel-tabela">
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>Código</th><th>Descrição</th><th>NCM</th><th>CFOP</th><th>Un.</th>
                  <th className="col-valor">Valor padrão</th><th>Status</th><th></th>
                </tr>
              </thead>
              <tbody>
                {produtos.map((produto) => (
                  <tr key={produto.id}>
                    <td className="num">{produto.codigo_interno}</td>
                    <td>{produto.descricao}</td>
                    <td className="num">{produto.ncm}</td>
                    <td className="num">{produto.cfop_padrao}</td>
                    <td>{produto.unidade}</td>
                    <td className="col-valor num">
                      {produto.valor_unitario_padrao ? `R$ ${produto.valor_unitario_padrao}` : "—"}
                    </td>
                    <td><span className={`pilula ${produto.ativo ? "autorizada" : "cancelada"}`}>{produto.ativo ? "Ativo" : "Inativo"}</span></td>
                    <td>
                      <button className="secundario" onClick={() => iniciarEdicao(produto)}>Editar</button>
                      <button className={produto.ativo ? "perigo" : ""} onClick={() => alternarAtivo(produto)}>
                        {produto.ativo ? "Inativar" : "Reativar"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
