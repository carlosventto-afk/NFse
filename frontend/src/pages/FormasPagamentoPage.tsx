import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Plus } from "lucide-react";
import { atualizarFormaPagamento, criarFormaPagamento, listarFormasPagamento } from "../api/formasPagamento";
import type { FormaPagamento, FormaPagamentoForm } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import PainelLateral from "../components/PainelLateral";
import { plural } from "../lib/formato";
import { BANDEIRAS, MEIOS_PAGAMENTO } from "../lib/nfe";

const VAZIO: FormaPagamentoForm = { nome: "", codigo_tpag: "03", cnpj_credenciadora: null, bandeira: null };
const ROTULO_MEIO = new Map(MEIOS_PAGAMENTO);
const ROTULO_BANDEIRA = new Map(BANDEIRAS);

const ehCartao = (codigo: string) => codigo === "03" || codigo === "04";

export default function FormasPagamentoPage() {
  const [formas, setFormas] = useState<FormaPagamento[]>([]);
  const [carregando, setCarregando] = useState(true);
  const [aba, setAba] = useState<"ativos" | "inativos" | "todos">("ativos");
  const [aberto, setAberto] = useState(false);
  const [editando, setEditando] = useState<FormaPagamento | null>(null);
  const [form, setForm] = useState<FormaPagamentoForm>(VAZIO);
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  async function carregar() {
    try {
      setFormas(await listarFormasPagamento());
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar as formas de pagamento");
    } finally {
      setCarregando(false);
    }
  }

  useEffect(() => {
    carregar();
  }, []);

  function iniciarNovo() {
    setEditando(null);
    setForm(VAZIO);
    setErro(null);
    setAberto(true);
  }

  function iniciarEdicao(forma: FormaPagamento) {
    setEditando(forma);
    setForm({
      nome: forma.nome, codigo_tpag: forma.codigo_tpag,
      cnpj_credenciadora: forma.cnpj_credenciadora, bandeira: forma.bandeira,
    });
    setErro(null);
    setAberto(true);
  }

  function fechar() {
    setAberto(false);
    setEditando(null);
  }

  const contagem = useMemo(() => ({
    ativos: formas.filter((f) => f.ativo).length,
    inativos: formas.filter((f) => !f.ativo).length,
    todos: formas.length,
  }), [formas]);

  const visiveis = useMemo(
    () => formas.filter((f) => (aba === "todos" ? true : aba === "ativos" ? f.ativo : !f.ativo)),
    [formas, aba],
  );

  function escolherMeio(codigo: string) {
    // Dados do cartão só existem para crédito/débito: ao trocar para outro meio, descarta.
    setForm((atual) => ({
      ...atual,
      codigo_tpag: codigo,
      cnpj_credenciadora: ehCartao(codigo) ? atual.cnpj_credenciadora : null,
      bandeira: ehCartao(codigo) ? atual.bandeira : null,
    }));
  }

  function dadosParaEnviar(): FormaPagamentoForm {
    return {
      ...form,
      nome: form.nome.trim(),
      cnpj_credenciadora: form.cnpj_credenciadora?.replace(/\D/g, "") || null,
      bandeira: form.bandeira || null,
    };
  }

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    setErro(null);
    setSalvando(true);
    try {
      if (editando) await atualizarFormaPagamento(editando.id, { ...dadosParaEnviar(), ativo: editando.ativo });
      else await criarFormaPagamento(dadosParaEnviar());
      fechar();
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar a forma de pagamento");
    } finally {
      setSalvando(false);
    }
  }

  async function alternarAtivo(forma: FormaPagamento) {
    try {
      await atualizarFormaPagamento(forma.id, {
        nome: forma.nome, codigo_tpag: forma.codigo_tpag,
        cnpj_credenciadora: forma.cnpj_credenciadora, bandeira: forma.bandeira, ativo: !forma.ativo,
      });
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível alterar a forma de pagamento");
    }
  }

  return (
    <div>
      <CabecalhoPagina
        titulo="Formas de pagamento"
        descricao="Formas que aparecem na emissão de NF-e e NFC-e. Para cartão, o CNPJ da credenciadora e a bandeira saem no XML; sem eles, o cartão vai como pagamento não integrado."
        acoes={<button onClick={iniciarNovo}><Plus size={16} aria-hidden="true" />Nova forma</button>}
      />

      {!aberto && erro && <p className="erro" role="alert">{erro}</p>}

      <div className="painel-tabela">
        <div className="abas" role="tablist" aria-label="Filtrar formas de pagamento">
          {([["ativos", "Ativas"], ["inativos", "Inativas"], ["todos", "Todas"]] as const).map(([chave, rotulo]) => (
            <button key={chave} role="tab" className="aba" aria-selected={aba === chave} onClick={() => setAba(chave)}>
              {rotulo}<span className="aba-contagem">{contagem[chave]}</span>
            </button>
          ))}
        </div>

        {carregando && formas.length === 0 ? (
          <div className="grade-vazia">Carregando formas de pagamento…</div>
        ) : visiveis.length === 0 ? (
          <div className="grade-vazia">
            <strong>Nenhuma forma de pagamento aqui.</strong>
            <button className="link-acao" onClick={iniciarNovo}>Cadastrar uma forma</button>
          </div>
        ) : (
          <div className="rolagem-tabela">
            <table>
              <thead>
                <tr>
                  <th>Nome</th><th>Meio (tPag)</th><th>Cartão</th><th>Situação</th>
                  <th className="col-acoes"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {visiveis.map((forma) => (
                  <tr key={forma.id}>
                    <td><button className="link-acao" onClick={() => iniciarEdicao(forma)}>{forma.nome}</button></td>
                    <td className="col-secundaria">{forma.codigo_tpag} — {ROTULO_MEIO.get(forma.codigo_tpag) ?? ""}</td>
                    <td className="col-secundaria">
                      {forma.bandeira ? `${ROTULO_BANDEIRA.get(forma.bandeira) ?? forma.bandeira} · ${forma.cnpj_credenciadora}` : "—"}
                    </td>
                    <td><span className={`pilula ${forma.ativo ? "autorizada" : "cancelada"}`}>{forma.ativo ? "Ativa" : "Inativa"}</span></td>
                    <td className="col-acoes">
                      <div className="celula-acoes">
                        <button className="secundario" onClick={() => iniciarEdicao(forma)}>Editar</button>
                        <button className={forma.ativo ? "acao-texto perigo" : "acao-texto"} onClick={() => alternarAtivo(forma)}>
                          {forma.ativo ? "Inativar" : "Reativar"}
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
          <span><strong>{plural(visiveis.length, "forma", "formas")}</strong></span>
        </div>
      </div>

      {aberto && (
        <PainelLateral
          titulo={editando ? editando.nome : "Nova forma de pagamento"}
          subtitulo={editando ? `Meio ${editando.codigo_tpag}` : "Opção para escolher na emissão"}
          aoFechar={fechar}
          aoEnviar={salvar}
          rodape={
            <>
              <button type="submit" disabled={salvando}>{salvando ? "Salvando…" : editando ? "Salvar alterações" : "Criar forma"}</button>
              <button type="button" className="secundario" onClick={fechar}>Cancelar</button>
              {erro && <span className="erro" role="alert">{erro}</span>}
            </>
          }
        >
          <section className="grupo-campos">
            <h3>Identificação</h3>
            <div className="linha-campos">
              <div className="form-linha">
                <label htmlFor="nome_forma">Nome</label>
                <input
                  id="nome_forma" required minLength={2} maxLength={60} value={form.nome}
                  onChange={(e) => setForm({ ...form, nome: e.target.value })}
                />
              </div>
              <div className="form-linha">
                <label htmlFor="meio_forma">Meio de pagamento (tPag)</label>
                <select id="meio_forma" value={form.codigo_tpag} onChange={(e) => escolherMeio(e.target.value)}>
                  {MEIOS_PAGAMENTO.map(([codigo, rotulo]) => <option key={codigo} value={codigo}>{codigo} — {rotulo}</option>)}
                </select>
                {form.codigo_tpag === "99" && <span className="ajuda">O nome vira a descrição do pagamento (xPag) no XML.</span>}
              </div>
            </div>
          </section>

          {ehCartao(form.codigo_tpag) && (
            <section className="grupo-campos">
              <h3>Cartão</h3>
              <p className="ajuda">Preencha os dois ou deixe os dois em branco (pagamento não integrado).</p>
              <div className="linha-campos">
                <div className="form-linha">
                  <label htmlFor="cnpj_credenciadora">CNPJ da credenciadora</label>
                  <input
                    id="cnpj_credenciadora" inputMode="numeric" maxLength={18} value={form.cnpj_credenciadora ?? ""}
                    onChange={(e) => setForm({ ...form, cnpj_credenciadora: e.target.value })}
                  />
                </div>
                <div className="form-linha">
                  <label htmlFor="bandeira">Bandeira</label>
                  <select id="bandeira" value={form.bandeira ?? ""} onChange={(e) => setForm({ ...form, bandeira: e.target.value || null })}>
                    <option value="">Não informar</option>
                    {BANDEIRAS.map(([codigo, rotulo]) => <option key={codigo} value={codigo}>{rotulo}</option>)}
                  </select>
                </div>
              </div>
            </section>
          )}
        </PainelLateral>
      )}
    </div>
  );
}
