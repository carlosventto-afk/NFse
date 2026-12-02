import { useEffect, useState, type FormEvent } from "react";
import { atualizarProduto, criarProduto, listarProdutos } from "../api/produtos";
import type { Produto, ProdutoForm } from "../api/types";
import { COMBUSTIVEIS_ANP, COMBUSTIVEL_OUTRO } from "../lib/combustiveisAnp";
import { CSOSN_ICMS, CST_ICMS, CST_MONOFASICOS, type CodigoIcms } from "../lib/icms";

const VAZIO: ProdutoForm = {
  codigo_interno: "", descricao: "", ncm: "", cfop_padrao: "", unidade: "",
  cst_icms: "", csosn_icms: "", valor_unitario_padrao: "", eh_substituicao_tributaria: false,
  codigo_anp: null, descricao_anp: null, percentual_biodiesel: null, aliquota_ad_rem_icms: null,
};

function normalizar(dados: ProdutoForm): ProdutoForm {
  return {
    ...dados,
    cst_icms: dados.cst_icms?.trim() || null,
    csosn_icms: dados.csosn_icms?.trim() || null,
    valor_unitario_padrao: dados.valor_unitario_padrao?.toString().trim() || null,
    codigo_anp: dados.codigo_anp?.trim() || null,
    descricao_anp: dados.descricao_anp?.trim() || null,
    percentual_biodiesel: dados.percentual_biodiesel?.toString().trim() || null,
    aliquota_ad_rem_icms: dados.aliquota_ad_rem_icms?.toString().trim() || null,
  };
}

// Qual opcao do seletor de combustivel representa o produto salvo: um item da lista
// (so se codigo E descricao baterem), "outro" (dados fora da lista) ou vazio.
function combustivelDoProduto(p: Pick<Produto, "codigo_anp" | "descricao_anp">): string {
  if (!p.codigo_anp && !p.descricao_anp) return "";
  const item = COMBUSTIVEIS_ANP.find((c) => c.codigo === p.codigo_anp && c.descricao === p.descricao_anp);
  return item ? item.codigo : COMBUSTIVEL_OUTRO;
}

interface SelectCodigoProps {
  id: string;
  rotulo: string;
  valor: string | null;
  opcoes: CodigoIcms[];
  onChange: (valor: string) => void;
}

function SelectCodigo({ id, rotulo, valor, opcoes, onChange }: SelectCodigoProps) {
  const atual = valor ?? "";
  // Produto antigo com codigo digitado a mao que nao esta na lista: mostra, em vez de esconder.
  const foraDaLista = atual !== "" && !opcoes.some((o) => o.codigo === atual);
  return (
    <div className="form-linha">
      <label htmlFor={id}>{rotulo}</label>
      <select id={id} value={atual} onChange={(e) => onChange(e.target.value)}>
        <option value="">— não informado —</option>
        {foraDaLista && <option value={atual}>{atual} — valor fora da lista</option>}
        {opcoes.map((o) => (
          <option key={o.codigo} value={o.codigo}>{o.codigo} — {o.descricao}</option>
        ))}
      </select>
    </div>
  );
}

export default function ProdutosPage() {
  const [produtos, setProdutos] = useState<Produto[]>([]);
  const [editando, setEditando] = useState<Produto | null>(null);
  const [form, setForm] = useState<ProdutoForm>(VAZIO);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [combustivel, setCombustivel] = useState<string>("");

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
    setCombustivel(combustivelDoProduto(produto));
  }

  function iniciarNovo() {
    setEditando(null);
    setForm(VAZIO);
    setCombustivel("");
  }

  function atualizarCampo<K extends keyof ProdutoForm>(campo: K, valor: ProdutoForm[K]) {
    setForm((atual) => ({ ...atual, [campo]: valor }));
  }

  // A aliquota ad rem so existe para CST monofasico: ao trocar para outro CST, descarta o valor.
  function escolherCst(valor: string) {
    setForm((atual) => ({
      ...atual,
      cst_icms: valor,
      aliquota_ad_rem_icms: CST_MONOFASICOS.includes(valor) ? atual.aliquota_ad_rem_icms : null,
    }));
  }

  // Item da lista preenche codigo e descricao oficiais (e o pBio sugerido); "outro" libera
  // digitacao livre; vazio limpa tudo. Sempre recomeca os campos para nao herdar dado de outro combustivel.
  function escolherCombustivel(valor: string) {
    setCombustivel(valor);
    const item = COMBUSTIVEIS_ANP.find((c) => c.codigo === valor);
    setForm((atual) => ({
      ...atual,
      codigo_anp: item ? item.codigo : null,
      descricao_anp: item ? item.descricao : null,
      percentual_biodiesel: item?.pbioSugerido ?? null,
    }));
  }

  const combustivelDaLista = COMBUSTIVEIS_ANP.find((c) => c.codigo === combustivel);
  const combustivelManual = combustivel === COMBUSTIVEL_OUTRO;
  const cstMonofasico = CST_MONOFASICOS.includes(form.cst_icms ?? "");
  const pedePbio = combustivelDaLista ? combustivelDaLista.pedePbio : combustivelManual;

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
        <SelectCodigo
          id="cst_icms" rotulo="CST ICMS (regime normal)" valor={form.cst_icms}
          opcoes={CST_ICMS} onChange={escolherCst}
        />
        <SelectCodigo
          id="csosn_icms" rotulo="CSOSN ICMS (Simples Nacional)" valor={form.csosn_icms}
          opcoes={CSOSN_ICMS} onChange={(valor) => atualizarCampo("csosn_icms", valor)}
        />
        <span className="ajuda">
          Preencha apenas um dos dois, de acordo com o regime da empresa. Empresa do Simples Nacional
          que vende combustível usa o CST monofásico (02, 15, 53 ou 61) em vez do CSOSN — é uma
          exceção prevista na legislação.
        </span>
        <label className="linha-checkbox" style={{ marginTop: "0.75rem" }}>
          <input
            type="checkbox" checked={form.eh_substituicao_tributaria}
            onChange={(e) => atualizarCampo("eh_substituicao_tributaria", e.target.checked)}
          />
          Produto sujeito a substituição tributária
        </label>

        <div className="subsecao-config">
          <h3>Combustível</h3>
          <div className="form-linha">
            <label htmlFor="combustivel">Combustível (ANP)</label>
            <select id="combustivel" value={combustivel} onChange={(e) => escolherCombustivel(e.target.value)}>
              <option value="">— não é combustível —</option>
              {COMBUSTIVEIS_ANP.map((c) => (
                <option key={c.codigo} value={c.codigo}>{c.descricao}</option>
              ))}
              <option value={COMBUSTIVEL_OUTRO}>Outro — informar manualmente</option>
            </select>
            <span className="ajuda">
              Só para produto que seja combustível: a NF-e exige o código e a descrição oficiais da ANP.
            </span>
          </div>

          {combustivel !== "" && (
            <>
              <div className="linha-campos">
                <div className="form-linha" style={{ flex: "0 0 9.5rem" }}>
                  <label htmlFor="codigo_anp">Código na ANP</label>
                  <input
                    id="codigo_anp" inputMode="numeric" maxLength={9} pattern="[0-9]{9}"
                    title="O código da ANP tem 9 dígitos"
                    required={!!form.descricao_anp}
                    readOnly={!combustivelManual}
                    style={combustivelManual ? undefined : { background: "var(--superficie-alt)" }}
                    value={form.codigo_anp ?? ""}
                    onChange={(e) => atualizarCampo("codigo_anp", e.target.value.replace(/\D/g, ""))}
                  />
                </div>
                <div className="form-linha">
                  <label htmlFor="descricao_anp">Descrição na ANP</label>
                  <input
                    id="descricao_anp" maxLength={95} minLength={2}
                    required={!!form.codigo_anp}
                    readOnly={!combustivelManual}
                    style={combustivelManual ? undefined : { background: "var(--superficie-alt)" }}
                    value={form.descricao_anp ?? ""}
                    onChange={(e) => atualizarCampo("descricao_anp", e.target.value)}
                  />
                </div>
              </div>
              <span className="ajuda" style={{ display: "block", marginBottom: "0.75rem" }}>
                {combustivelManual
                  ? "Digite exatamente como consta na tabela de produtos da ANP (SIMP). O código tem 9 dígitos."
                  : "Preenchidos automaticamente com o texto oficial da ANP. Confira antes de salvar."}
              </span>
            </>
          )}

          {combustivelDaLista?.monofasico && !cstMonofasico && (
            <span className="ajuda" style={{ display: "block", marginBottom: "0.75rem" }}>
              Este combustível costuma ser tributado em regime monofásico: confira se o CST escolhido
              acima é um dos monofásicos (02, 15, 53 ou 61).
            </span>
          )}

          {pedePbio && (
            <div className="form-linha">
              <label htmlFor="percentual_biodiesel">Percentual de biodiesel (%)</label>
              <input
                id="percentual_biodiesel" type="number" min="0" max="100" step="any"
                value={form.percentual_biodiesel ?? ""}
                onChange={(e) => atualizarCampo("percentual_biodiesel", e.target.value)}
              />
              <span className="ajuda">
                {combustivelDaLista?.pbioSugerido
                  ? `Valor sugerido pela tabela: ${combustivelDaLista.pbioSugerido}%. Ajuste se o percentual vigente for outro.`
                  : "Informe o percentual de biodiesel vigente na mistura deste combustível."}
              </span>
            </div>
          )}

          {cstMonofasico && (
            <div className="form-linha">
              <label htmlFor="aliquota_ad_rem_icms">Alíquota ad rem do ICMS (R$ por litro)</label>
              <input
                id="aliquota_ad_rem_icms" type="number" min="0.0001" step="any"
                value={form.aliquota_ad_rem_icms ?? ""}
                onChange={(e) => atualizarCampo("aliquota_ad_rem_icms", e.target.value)}
              />
              <span className="ajuda">
                Valor em reais por litro definido no convênio do ICMS monofásico.
              </span>
            </div>
          )}
        </div>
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
