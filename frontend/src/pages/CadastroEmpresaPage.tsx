import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import CabecalhoPagina from "../components/CabecalhoPagina";
import { criarEmpresa, type DadosEmpresaForm } from "../api/empresas";
import { formatarDocumento } from "../lib/formato";

const VAZIO: DadosEmpresaForm = {
  cnpj: "", inscricao_municipal: "", municipio_ibge: "", local_prestacao_ibge: "",
  op_simp_nac: "3", regime_apuracao_sn: "", codigo_tributacao: "", codigo_tributacao_municipal: "",
  cnae: "", nbs_code: "", aliquota_iss: "", ibs_cbs_cst: "", ibs_cbs_classificacao: "", ibs_cbs_codigo_indicador_operacao: "",
  descricao_servico_padrao: "", emite_nfse: "true", ambiente: "homologacao",
  senha_certificado: "", titular_email: "",
  provedor_emissao: "direto", razao_social: "", logradouro: "", numero: "", complemento: "", bairro: "", cep: "",
};

export default function CadastroEmpresaPage() {
  const { recarregarEmpresas } = useAuth();
  const [dados, setDados] = useState<DadosEmpresaForm>(VAZIO);
  const [pfx, setPfx] = useState<File | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [sucesso, setSucesso] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  function atualizar(campo: keyof DadosEmpresaForm, valor: string) {
    setDados((atual) => ({ ...atual, [campo]: valor }));
  }

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    if (!pfx) {
      setErro("Escolha o arquivo .pfx do certificado digital.");
      return;
    }
    setErro(null);
    setSucesso(null);
    setEnviando(true);
    try {
      const semNfse = dados.emite_nfse !== "true";
      const empresa = await criarEmpresa(
        semNfse ? { ...dados, codigo_tributacao: "", codigo_tributacao_municipal: "", descricao_servico_padrao: "" } : dados,
        pfx,
      );
      setSucesso(`Empresa ${formatarDocumento(empresa.cnpj)} cadastrada.`);
      await recarregarEmpresas();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível cadastrar a empresa");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="pagina-config">
      <CabecalhoPagina
        titulo="Cadastrar empresa"
        descricao="O mínimo para a empresa existir no sistema. Código NBS e provedor de emissão ficam para as Configurações, logo depois de criar."
      />

      {sucesso && (
        <div className="faixa faixa-ok" role="status">
          <CheckCircle2 size={20} aria-hidden="true" />
          <div>
            <strong>{sucesso}</strong>
            <p>Agora configure o código NBS e o provedor de emissão em <Link to="/editar-empresa">Configurações</Link>. Sem o NBS certo a prefeitura rejeita a nota (erro E0316); o provedor errado também pode rejeitar, conforme o regime e o município (ex.: Simples Nacional em Belém).</p>
          </div>
        </div>
      )}

      <form onSubmit={enviar}>
        <section className="secao-config">
          <h2>Titular e identificação</h2>
          <div className="grade-campos">
            <div className="form-linha campo-largo">
              <label htmlFor="titular_email">E-mail do titular</label>
              <input id="titular_email" type="email" required value={dados.titular_email}
                onChange={(e) => atualizar("titular_email", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="cnpj">CNPJ</label>
              <input id="cnpj" required inputMode="numeric" value={dados.cnpj} onChange={(e) => atualizar("cnpj", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="im">Inscrição municipal <span className="exemplo-campo">ex.: 4441501</span></label>
              <input id="im" value={dados.inscricao_municipal} placeholder="Se o município exigir"
                onChange={(e) => atualizar("inscricao_municipal", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="municipio">Código IBGE do município</label>
              <input id="municipio" required inputMode="numeric" value={dados.municipio_ibge}
                onChange={(e) => atualizar("municipio_ibge", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="local_prestacao">Código IBGE do local da prestação</label>
              <input id="local_prestacao" inputMode="numeric" value={dados.local_prestacao_ibge} placeholder="Em branco = mesmo município"
                onChange={(e) => atualizar("local_prestacao_ibge", e.target.value)} />
            </div>
            <label className="linha-checkbox campo-largo">
              <input type="checkbox" checked={dados.emite_nfse === "true"}
                onChange={(e) => atualizar("emite_nfse", e.target.checked ? "true" : "false")} />
              Esta empresa emite NFS-e (nota de serviço)
            </label>
            {dados.emite_nfse === "true" && (
            <div className="form-linha campo-largo">
              <label htmlFor="descricao">Descrição padrão do serviço</label>
              <input id="descricao" required value={dados.descricao_servico_padrao}
                onChange={(e) => atualizar("descricao_servico_padrao", e.target.value)} />
            </div>
            )}
          </div>
        </section>

        <section className="secao-config">
          <h2>Tributação</h2>
          <div className="grade-campos">
            <div className="form-linha">
              <label htmlFor="regime">Regime tributário</label>
              <select id="regime" value={dados.op_simp_nac} onChange={(e) => atualizar("op_simp_nac", e.target.value)}>
                <option value="1">Não optante pelo Simples</option>
                <option value="2">Optante MEI</option>
                <option value="3">Optante ME/EPP</option>
              </select>
            </div>
            {dados.op_simp_nac === "3" && (
              <div className="form-linha">
                <label htmlFor="regime_apuracao">Regime de apuração do Simples Nacional</label>
                <select id="regime_apuracao" value={dados.regime_apuracao_sn}
                  onChange={(e) => atualizar("regime_apuracao_sn", e.target.value)}>
                  <option value="">Não informar (o município pode exigir)</option>
                  <option value="1">Tributos federais e municipal apurados pelo SN</option>
                  <option value="2">Federais pelo SN, ISSQN por fora do SN</option>
                  <option value="3">Federais e municipal por fora do SN</option>
                </select>
              </div>
            )}
            {dados.emite_nfse === "true" && (
            <div className="form-linha">
              <label htmlFor="cod_trib">Código de tributação nacional <span className="exemplo-campo">ex.: 141001</span></label>
              <input id="cod_trib" required inputMode="numeric" value={dados.codigo_tributacao}
                onChange={(e) => atualizar("codigo_tributacao", e.target.value)} />
            </div>
            )}
            <div className="form-linha">
              <label htmlFor="cod_trib_mun">Código de tributação municipal <span className="exemplo-campo">ex.: 002</span></label>
              <input id="cod_trib_mun" maxLength={3} inputMode="numeric" value={dados.codigo_tributacao_municipal} placeholder="3 dígitos, se o município exigir"
                onChange={(e) => atualizar("codigo_tributacao_municipal", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="cnae">CNAE <span className="exemplo-campo">ex.: 9601701</span></label>
              <input id="cnae" maxLength={10} inputMode="numeric" value={dados.cnae} placeholder="Só dígitos; Belém exige"
                onChange={(e) => atualizar("cnae", e.target.value)} />
            </div>
          </div>
        </section>

        <section className="secao-config">
          <h2>Emissão e certificado</h2>
          <div className="grade-campos">
            <div className="form-linha">
              <label htmlFor="ambiente">Ambiente</label>
              <select id="ambiente" value={dados.ambiente} onChange={(e) => atualizar("ambiente", e.target.value)}>
                <option value="homologacao">Homologação (testes, sem valor fiscal)</option>
                <option value="producao">Produção (notas com valor fiscal)</option>
              </select>
            </div>
            <div className="form-linha">
              <label htmlFor="pfx">Certificado digital (.pfx)</label>
              <input id="pfx" type="file" accept=".pfx" required
                onChange={(e) => setPfx(e.target.files?.[0] ?? null)} />
            </div>
            <div className="form-linha">
              <label htmlFor="senha_cert">Senha do certificado</label>
              <input id="senha_cert" type="password" required value={dados.senha_certificado}
                onChange={(e) => atualizar("senha_certificado", e.target.value)} />
            </div>
          </div>
        </section>

        <div className="barra-salvar">
          <button type="submit" disabled={enviando}>{enviando ? "Cadastrando…" : "Cadastrar empresa"}</button>
          {erro && <span className="erro" role="alert">{erro}</span>}
        </div>
      </form>
    </div>
  );
}
