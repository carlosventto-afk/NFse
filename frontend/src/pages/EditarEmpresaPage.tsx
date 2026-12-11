import { useEffect, useState, type FormEvent } from "react";
import { CircleCheck, PlugZap, TriangleAlert } from "lucide-react";
import {
  definirNumeracao, definirNumeracaoNfce, definirNumeracaoNfe, editarEmpresa, obterMinhaEmpresa, obterNumeracao,
  obterNumeracaoNfce, obterNumeracaoNfe, type DadosEdicaoEmpresa,
} from "../api/empresas";
import { testarConexaoSefaz } from "../api/emissoesNfe";
import type { StatusSefaz } from "../api/types";
import { CLASS_TRIB_IBS_CBS, CST_IBS_CBS, IND_OP_IBS_CBS } from "../lib/reformaTributaria";
import { REGIMES_CRT } from "../lib/nfe";
import CabecalhoPagina from "../components/CabecalhoPagina";
import CampoMunicipio from "../components/CampoMunicipio";

const SECOES: Array<[string, string]> = [
  ["identificacao", "Identificação"],
  ["endereco", "Endereço"],
  ["tributacao", "Tributação"],
  ["reforma", "Reforma tributária"],
  ["numeracao", "NFS-e"],
  ["emitente", "Emitente NF-e/NFC-e"],
  ["nfe", "NF-e"],
  ["nfce", "NFC-e"],
  ["provedor", "Provedor"],
  ["certificado", "Certificado"],
];

const NOME_AUTORIZADOR: Record<string, string> = {
  SVRS: "SEFAZ Virtual do RS (SVRS)",
  SVAN: "SEFAZ Virtual do Ambiente Nacional (SVAN)",
};

const VAZIO: DadosEdicaoEmpresa = {
  cnpj: "", inscricao_municipal: "", municipio_ibge: "", local_prestacao_ibge: "",
  op_simp_nac: "3", regime_apuracao_sn: "", codigo_tributacao: "", codigo_tributacao_municipal: "",
  cnae: "", nbs_code: "", aliquota_iss: "", ibs_cbs_cst: "", ibs_cbs_classificacao: "", ibs_cbs_codigo_indicador_operacao: "",
  descricao_servico_padrao: "", emite_nfse: "true", ambiente: "homologacao",
  ambiente_nfe: "homologacao", ambiente_nfce: "homologacao",
  senha_certificado: "",
  provedor_emissao: "direto", razao_social: "", logradouro: "", numero: "", complemento: "", bairro: "", cep: "",
  uf: "", crt: "", inscricao_estadual: "", nome_fantasia: "", telefone: "", aliquota_credito_sn: "",
  nfce_id_csc: "", nfce_csc: "",
};

// Teste de conexão por modelo: NF-e e NFC-e usam servidores diferentes na SEFAZ.
function TesteConexaoSefaz({ modelo }: { modelo: 55 | 65 }) {
  const nome = modelo === 65 ? "NFC-e" : "NF-e";
  const [status, setStatus] = useState<StatusSefaz | null>(null);
  const [erroTeste, setErroTeste] = useState<string | null>(null);
  const [testando, setTestando] = useState(false);

  async function testar() {
    setTestando(true);
    setStatus(null);
    setErroTeste(null);
    try {
      setStatus(await testarConexaoSefaz(modelo));
    } catch (e) {
      setErroTeste(e instanceof Error ? e.message : "Não foi possível testar a conexão");
    } finally {
      setTestando(false);
    }
  }

  return (
    <div className="subsecao-config">
      <h3>Conexão com a SEFAZ</h3>
      <p className="ajuda">
        Consulta se o serviço de {nome} está no ar, usando o certificado e o ambiente da {nome} já salvos.
        Não emite nada. Salve antes se mudou o certificado ou o ambiente.
      </p>
      <div className="teste-sefaz">
        <button type="button" className="secundario" onClick={testar} disabled={testando}>
          <PlugZap size={16} aria-hidden="true" />{testando ? "Consultando a SEFAZ…" : "Testar conexão"}
        </button>
        {status && (
          <div className={`faixa ${status.em_operacao ? "faixa-ok" : "faixa-erro"}`} role="status">
            {status.em_operacao
              ? <CircleCheck size={18} aria-hidden="true" />
              : <TriangleAlert size={18} aria-hidden="true" />}
            <div>
              <strong>
                {status.em_operacao ? "Conectado. A SEFAZ está recebendo notas." : "A SEFAZ não confirmou a conexão"}
              </strong>
              <p>
                {NOME_AUTORIZADOR[status.autorizador] ?? `SEFAZ ${status.autorizador}`},{" "}
                {status.ambiente === "producao" ? "produção" : "homologação"}:{" "}
                {status.codigo ? `${status.codigo} — ` : ""}{status.mensagem}
              </p>
            </div>
          </div>
        )}
        {erroTeste && (
          <div className="faixa faixa-erro" role="alert">
            <TriangleAlert size={18} aria-hidden="true" />
            <div><strong>Não foi possível testar</strong><p>{erroTeste}</p></div>
          </div>
        )}
      </div>
    </div>
  );
}

function CampoAmbiente({ id, valor, aoMudar }: { id: string; valor: string; aoMudar: (v: string) => void }) {
  return (
    <div className="form-linha">
      <label htmlFor={id}>Ambiente</label>
      <select id={id} value={valor} onChange={(e) => aoMudar(e.target.value)}>
        <option value="homologacao">Homologação (testes, sem valor fiscal)</option>
        <option value="producao">Produção</option>
      </select>
    </div>
  );
}

export default function EditarEmpresaPage() {
  const [dados, setDados] = useState<DadosEdicaoEmpresa>(VAZIO);
  const [serie, setSerie] = useState("");
  const [proximoNumero, setProximoNumero] = useState("");
  const [serieNfe, setSerieNfe] = useState("");
  const [proximoNumeroNfe, setProximoNumeroNfe] = useState("");
  const [serieNfce, setSerieNfce] = useState("");
  const [proximoNumeroNfce, setProximoNumeroNfce] = useState("");
  const [pfx, setPfx] = useState<File | null>(null);
  const [forcarReprovisionamento, setForcarReprovisionamento] = useState(false);
  const [certificadoValidoAte, setCertificadoValidoAte] = useState<string | null>(null);
  const [spedyEmpresaId, setSpedyEmpresaId] = useState<string | null>(null);
  const [reformaAberta, setReformaAberta] = useState(false);
  const [carregando, setCarregando] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [sucesso, setSucesso] = useState<string | null>(null);
  const [cscConfigurado, setCscConfigurado] = useState(false);

  useEffect(() => {
    Promise.all([obterMinhaEmpresa(), obterNumeracao(), obterNumeracaoNfe(), obterNumeracaoNfce()])
      .then(([empresa, numeracao, numeracaoNfe, numeracaoNfce]) => {
        setDados({
          cnpj: empresa.cnpj,
          inscricao_municipal: empresa.inscricao_municipal ?? "",
          municipio_ibge: empresa.municipio_ibge,
          local_prestacao_ibge: empresa.local_prestacao_ibge ?? "",
          op_simp_nac: String(empresa.op_simp_nac),
          regime_apuracao_sn: empresa.regime_apuracao_sn != null ? String(empresa.regime_apuracao_sn) : "",
          codigo_tributacao: empresa.codigo_tributacao,
          codigo_tributacao_municipal: empresa.codigo_tributacao_municipal ?? "",
          cnae: empresa.cnae ?? "",
          nbs_code: empresa.nbs_code ?? "",
          aliquota_iss: empresa.aliquota_iss != null ? String(empresa.aliquota_iss) : "",
          ibs_cbs_cst: empresa.ibs_cbs_cst != null ? String(empresa.ibs_cbs_cst) : "",
          ibs_cbs_classificacao: empresa.ibs_cbs_classificacao != null ? String(empresa.ibs_cbs_classificacao) : "",
          ibs_cbs_codigo_indicador_operacao: empresa.ibs_cbs_codigo_indicador_operacao ?? "",
          descricao_servico_padrao: empresa.descricao_servico_padrao,
          emite_nfse: empresa.emite_nfse ? "true" : "false",
          ambiente: empresa.ambiente,
          ambiente_nfe: empresa.ambiente_nfe,
          ambiente_nfce: empresa.ambiente_nfce,
          senha_certificado: "",
          provedor_emissao: empresa.provedor_emissao,
          razao_social: empresa.razao_social ?? "",
          logradouro: empresa.logradouro ?? "",
          numero: empresa.numero ?? "",
          complemento: empresa.complemento ?? "",
          bairro: empresa.bairro ?? "",
          cep: empresa.cep ?? "",
          uf: empresa.uf ?? "",
          crt: empresa.crt != null ? String(empresa.crt) : "",
          inscricao_estadual: empresa.inscricao_estadual ?? "",
          nome_fantasia: empresa.nome_fantasia ?? "",
          telefone: empresa.telefone ?? "",
          aliquota_credito_sn: empresa.aliquota_credito_sn ?? "",
          nfce_id_csc: empresa.nfce_id_csc ?? "",
          nfce_csc: "",
        });
        setCscConfigurado(empresa.nfce_csc_configurado);
        setCertificadoValidoAte(empresa.certificado_valido_ate);
        setSpedyEmpresaId(empresa.spedy_empresa_id);
        setReformaAberta(Boolean(empresa.ibs_cbs_cst));
        setSerie(numeracao.serie);
        setProximoNumero(String(numeracao.proximo_numero));
        setSerieNfe(numeracaoNfe.serie);
        setProximoNumeroNfe(String(numeracaoNfe.proximo_numero));
        setSerieNfce(numeracaoNfce.serie);
        setProximoNumeroNfce(String(numeracaoNfce.proximo_numero));
      })
      .catch((e) => setErro(e instanceof Error ? e.message : "Não foi possível carregar a empresa"))
      .finally(() => setCarregando(false));
  }, []);

  function atualizar(campo: keyof DadosEdicaoEmpresa, valor: string) {
    setDados((atual) => ({ ...atual, [campo]: valor }));
  }

  function atualizarCstIbsCbs(valor: string) {
    // Troca de CST invalida a classificação tributária escolhida antes (os 6
    // dígitos de ibs_cbs_classificacao sempre começam com o CST pai).
    setDados((atual) => ({ ...atual, ibs_cbs_cst: valor, ibs_cbs_classificacao: "" }));
  }

  const classificacoesDoCst = CLASS_TRIB_IBS_CBS.filter((c) => c.cst === dados.ibs_cbs_cst);
  const simplesNacional = dados.crt === "1" || dados.crt === "2";

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    setErro(null);
    setSucesso(null);
    setEnviando(true);
    try {
      const empresa = await editarEmpresa(dados, pfx, forcarReprovisionamento);
      setCertificadoValidoAte(empresa.certificado_valido_ate);
      setSpedyEmpresaId(empresa.spedy_empresa_id);
      setPfx(null);
      setCscConfigurado(empresa.nfce_csc_configurado);
      setDados((atual) => ({ ...atual, nfce_id_csc: empresa.nfce_id_csc ?? "", nfce_csc: "" }));
      const reprovisionou = forcarReprovisionamento;
      setForcarReprovisionamento(false);

      try {
        const numeracao = await definirNumeracao({ serie, proximo_numero: Number(proximoNumero) });
        setSerie(numeracao.serie);
        setProximoNumero(String(numeracao.proximo_numero));
      } catch (eNumeracao) {
        setErro(
          "Os dados da empresa foram salvos, mas a numeração da NFS-e não pôde ser atualizada: "
          + (eNumeracao instanceof Error ? eNumeracao.message : "erro desconhecido"),
        );
        return;
      }

      try {
        const numeracaoNfe = await definirNumeracaoNfe({ serie: serieNfe, proximo_numero: Number(proximoNumeroNfe) });
        setSerieNfe(numeracaoNfe.serie);
        setProximoNumeroNfe(String(numeracaoNfe.proximo_numero));
        const numeracaoNfce = await definirNumeracaoNfce({ serie: serieNfce, proximo_numero: Number(proximoNumeroNfce) });
        setSerieNfce(numeracaoNfce.serie);
        setProximoNumeroNfce(String(numeracaoNfce.proximo_numero));
        setSucesso(
          reprovisionou
            ? "Empresa reprovisionada na Spedy com uma chave nova, e numeração atualizada."
            : "Configurações salvas.",
        );
      } catch (eNumeracaoNfe) {
        setErro(
          "Os dados da empresa e a numeração da NFS-e foram salvos, mas a numeração da NF-e/NFC-e não pôde "
          + "ser atualizada: " + (eNumeracaoNfe instanceof Error ? eNumeracaoNfe.message : "erro desconhecido"),
        );
      }
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar as alterações");
    } finally {
      setEnviando(false);
    }
  }

  if (carregando) {
    return <p>Carregando...</p>;
  }

  return (
    <div className="pagina-config">
      <CabecalhoPagina
        titulo="Configurações da empresa"
        descricao="Dados fiscais, numeração das notas e o provedor usado para emitir. Tudo salva junto, de uma vez."
      />
      {/* Navegacao por secoes no lugar de abas: o formulario salva tudo de
          uma vez e tem campos obrigatorios -- esconder secoes faria a
          validacao do navegador falhar em campo invisivel. */}
      <nav className="abas abas-ancora" aria-label="Seções da configuração">
        {SECOES.map(([id, rotulo]) => (
          <a key={id} className="aba" href={`#${id}`}>{rotulo}</a>
        ))}
      </nav>
      <form onSubmit={enviar}>
        <section id="identificacao" className="secao-config">
          <h2>Identificação</h2>
          <p className="ajuda">Quem é a empresa perante a prefeitura e o sistema de notas.</p>
          <div className="grade-campos">
            <div className="form-linha">
              <label htmlFor="cnpj">CNPJ</label>
              <input id="cnpj" required value={dados.cnpj} onChange={(e) => atualizar("cnpj", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="im">Inscrição municipal <span className="exemplo-campo">ex.: 4441501</span></label>
              <input id="im" placeholder="Deixe em branco se o município não exigir" value={dados.inscricao_municipal}
                onChange={(e) => atualizar("inscricao_municipal", e.target.value)} />
            </div>
            <CampoMunicipio
              id="municipio" rotulo="Município" obrigatorio codigo={dados.municipio_ibge}
              aoEscolher={(m) => setDados((atual) => ({
                ...atual, municipio_ibge: m?.codigo ?? "", uf: m?.uf ?? atual.uf,
              }))}
            />
            <div className="form-linha">
              <label htmlFor="local_prestacao">Código IBGE do local da prestação</label>
              <input id="local_prestacao" placeholder="Deixe em branco se for o mesmo município acima"
                value={dados.local_prestacao_ibge}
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

        <section id="endereco" className="secao-config">
          <h2>Razão social e endereço</h2>
          <p className="ajuda">Saem como emitente na NF-e e são enviados à Spedy quando ela é o provedor.</p>
          <div className="grade-campos">
            <div className="form-linha campo-largo">
              <label htmlFor="razao_social">Razão social</label>
              <input id="razao_social" required={dados.provedor_emissao === "spedy"} value={dados.razao_social}
                onChange={(e) => atualizar("razao_social", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="nome_fantasia">Nome fantasia <span className="exemplo-campo">opcional</span></label>
              <input id="nome_fantasia" maxLength={60} value={dados.nome_fantasia}
                onChange={(e) => atualizar("nome_fantasia", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="telefone">Telefone <span className="exemplo-campo">com DDD</span></label>
              <input id="telefone" inputMode="tel" value={dados.telefone}
                onChange={(e) => atualizar("telefone", e.target.value)} />
            </div>
            <div className="form-linha campo-largo">
              <label htmlFor="logradouro">Logradouro</label>
              <input id="logradouro" value={dados.logradouro}
                onChange={(e) => atualizar("logradouro", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="numero_end">Número</label>
              <input id="numero_end" value={dados.numero}
                onChange={(e) => atualizar("numero", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="complemento">Complemento</label>
              <input id="complemento" value={dados.complemento}
                onChange={(e) => atualizar("complemento", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="bairro">Bairro</label>
              <input id="bairro" value={dados.bairro}
                onChange={(e) => atualizar("bairro", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="cep">CEP</label>
              <input id="cep" inputMode="numeric" maxLength={8} value={dados.cep}
                onChange={(e) => atualizar("cep", e.target.value.replace(/\D/g, ""))} />
            </div>
          </div>
        </section>

        <section id="tributacao" className="secao-config">
          <h2>Tributação</h2>
          <p className="ajuda">Como o serviço desta empresa é classificado e tributado.</p>
          <div className="grade-campos">
            <div className="form-linha">
              <label htmlFor="regime">Regime tributário</label>
              <select id="regime" value={dados.op_simp_nac} onChange={(e) => atualizar("op_simp_nac", e.target.value)}>
                <option value="1">Não optante</option>
                <option value="2">Optante MEI</option>
                <option value="3">Optante ME/EPP</option>
              </select>
            </div>
            {dados.op_simp_nac === "3" && (
              <div className="form-linha">
                <label htmlFor="regime_apuracao">Regime de apuração do Simples Nacional</label>
                <select id="regime_apuracao" value={dados.regime_apuracao_sn}
                  onChange={(e) => atualizar("regime_apuracao_sn", e.target.value)}>
                  <option value="">Não informar (padrão — município pode exigir)</option>
                  <option value="1">Tributos federais e municipal apurados pelo SN</option>
                  <option value="2">Federais pelo SN, ISSQN por fora do SN</option>
                  <option value="3">Federais e municipal por fora do SN</option>
                </select>
              </div>
            )}
            {dados.emite_nfse === "true" && (
            <div className="form-linha">
              <label htmlFor="cod_trib">Código de tributação nacional <span className="exemplo-campo">ex.: 141001</span></label>
              <input id="cod_trib" required value={dados.codigo_tributacao}
                onChange={(e) => atualizar("codigo_tributacao", e.target.value)} />
            </div>
            )}
            <div className="form-linha">
              <label htmlFor="cod_trib_mun">Código de tributação municipal <span className="exemplo-campo">ex.: 002</span></label>
              <input id="cod_trib_mun" maxLength={3} placeholder="3 dígitos — só se o município exigir"
                value={dados.codigo_tributacao_municipal}
                onChange={(e) => atualizar("codigo_tributacao_municipal", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="cnae">CNAE <span className="exemplo-campo">ex.: 9601701</span></label>
              <input id="cnae" maxLength={10} placeholder="Só dígitos — Belém, por exemplo, exige pra emitir"
                value={dados.cnae}
                onChange={(e) => atualizar("cnae", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="nbs_code">Código NBS <span className="exemplo-campo">ex.: 1.2601.10.00</span></label>
              <input id="nbs_code" maxLength={20} placeholder="Formato X.XXXX.XX.XX"
                value={dados.nbs_code}
                onChange={(e) => atualizar("nbs_code", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="aliquota_iss">Alíquota de ISS (%)</label>
              <input id="aliquota_iss" inputMode="decimal" placeholder="Opcional"
                value={dados.aliquota_iss}
                onChange={(e) => atualizar("aliquota_iss", e.target.value)} />
            </div>
          </div>
        </section>

        <details id="reforma" className="secao-config" open={reformaAberta} onToggle={(e) => setReformaAberta(e.currentTarget.open)}>
          <summary>
            <span className="resumo-secao">
              <h2>Reforma tributária (IBS/CBS)</h2>
              <span className="ajuda">Opcional — confirme com o contador antes de preencher</span>
            </span>
            <span className="seta">▾</span>
          </summary>
          <p className="ajuda">
            Tabela oficial (Portal Nacional da NFS-e, Informe Técnico 2025.002 e Anexo VII). Sem os três
            campos preenchidos juntos, nada é enviado.
          </p>
          <div className="grade-campos">
            <div className="form-linha">
              <label htmlFor="ibs_cbs_cst">CST do IBS/CBS</label>
              <select id="ibs_cbs_cst" value={dados.ibs_cbs_cst}
                onChange={(e) => atualizarCstIbsCbs(e.target.value)}>
                <option value="">Não informar</option>
                {CST_IBS_CBS.map((c) => (
                  <option key={c.codigo} value={c.codigo}>{c.codigo} - {c.nome}</option>
                ))}
              </select>
            </div>
            <div className="form-linha">
              <label htmlFor="ibs_cbs_classificacao">Classificação tributária</label>
              <select id="ibs_cbs_classificacao" value={dados.ibs_cbs_classificacao} disabled={!dados.ibs_cbs_cst}
                onChange={(e) => atualizar("ibs_cbs_classificacao", e.target.value)}>
                <option value="">{dados.ibs_cbs_cst ? "Não informar" : "Escolha o CST primeiro"}</option>
                {classificacoesDoCst.map((c) => (
                  <option key={c.codigo} value={c.codigo}>{c.codigo} - {c.nome}</option>
                ))}
              </select>
            </div>
            <div className="form-linha campo-largo">
              <label htmlFor="ibs_cbs_codigo_indicador_operacao">Código indicador da operação</label>
              <select id="ibs_cbs_codigo_indicador_operacao" value={dados.ibs_cbs_codigo_indicador_operacao}
                onChange={(e) => atualizar("ibs_cbs_codigo_indicador_operacao", e.target.value)}>
                <option value="">Não informar</option>
                {IND_OP_IBS_CBS.map((i) => (
                  <option key={i.codigo} value={i.codigo}>{i.codigo} - {i.caracteristica}</option>
                ))}
              </select>
            </div>
          </div>
        </details>

        <section id="numeracao" className="secao-config">
          <h2>Ambiente e numeração da NFS-e</h2>
          <p className="ajuda">Ambiente de testes ou real da NFS-e, e a série/número da próxima NFS-e.</p>
          <div className="grade-campos">
            <CampoAmbiente id="ambiente" valor={dados.ambiente} aoMudar={(v) => atualizar("ambiente", v)} />
            <div className="form-linha">
              <label htmlFor="serie">Série</label>
              <input id="serie" required maxLength={5} value={serie} onChange={(e) => setSerie(e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="proximo_numero">Próximo número</label>
              <input
                id="proximo_numero" type="number" min={1} required
                value={proximoNumero} onChange={(e) => setProximoNumero(e.target.value)}
              />
            </div>
          </div>

        </section>

        <section id="emitente" className="secao-config">
          <h2>Emitente da NF-e e da NFC-e</h2>
          <p className="ajuda">
            Dados do CNPJ que a SEFAZ confere em toda NF-e e NFC-e. A inscrição estadual é obrigatória para emitir.
          </p>
          <div className="grade-campos">
            <div className="form-linha">
              <label htmlFor="inscricao_estadual">Inscrição estadual</label>
              <input id="inscricao_estadual" value={dados.inscricao_estadual}
                onChange={(e) => atualizar("inscricao_estadual", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="crt">Regime tributário na NF-e</label>
              <select id="crt" value={dados.crt} onChange={(e) => atualizar("crt", e.target.value)}>
                <option value="">Escolha o regime</option>
                {REGIMES_CRT.map(([codigo, nome]) => <option key={codigo} value={codigo}>{nome}</option>)}
              </select>
            </div>
            <div className="form-linha">
              <label htmlFor="uf_emitente">Estado</label>
              <input id="uf_emitente" readOnly value={dados.uf || "Escolha o município na Identificação"} />
              <span className="ajuda">Vem do município da empresa.</span>
            </div>
            {simplesNacional && (
              <div className="form-linha">
                <label htmlFor="aliquota_credito_sn">
                  Alíquota de crédito do Simples (%) <span className="exemplo-campo">ex.: 2,56</span>
                </label>
                <input id="aliquota_credito_sn" inputMode="decimal" value={dados.aliquota_credito_sn}
                  onChange={(e) => atualizar("aliquota_credito_sn", e.target.value)} />
                <span className="ajuda">Só para produtos com CSOSN 101. O contador informa pela faixa de faturamento.</span>
              </div>
            )}
          </div>

        </section>

        <section id="nfe" className="secao-config">
          <h2>NF-e (venda de mercadorias, modelo 55)</h2>
          <p className="ajuda">Ambiente e numeração próprios — não compartilha nada com a NFS-e nem com a NFC-e.</p>
          <div className="grade-campos">
            <CampoAmbiente id="ambiente_nfe" valor={dados.ambiente_nfe} aoMudar={(v) => atualizar("ambiente_nfe", v)} />
            <div className="form-linha">
              <label htmlFor="serie_nfe">Série</label>
              <input
                id="serie_nfe" required maxLength={3} value={serieNfe}
                onChange={(e) => setSerieNfe(e.target.value)}
              />
            </div>
            <div className="form-linha">
              <label htmlFor="proximo_numero_nfe">Próximo número</label>
              <input
                id="proximo_numero_nfe" type="number" min={1} required
                value={proximoNumeroNfe} onChange={(e) => setProximoNumeroNfe(e.target.value)}
              />
            </div>
          </div>
          <TesteConexaoSefaz modelo={55} />
        </section>

        <section id="nfce" className="secao-config">
          <h2>NFC-e (cupom fiscal eletrônico, modelo 65)</h2>
          <p className="ajuda">
            Servidor, ambiente e numeração próprios. O CSC é gerado no portal da SEFAZ do seu estado e entra no
            QR Code de toda NFC-e; fica guardado cifrado e não é exibido de novo.
          </p>
          <div className="grade-campos">
            <CampoAmbiente id="ambiente_nfce" valor={dados.ambiente_nfce} aoMudar={(v) => atualizar("ambiente_nfce", v)} />
            <div className="form-linha">
              <label htmlFor="serie_nfce">Série</label>
              <input
                id="serie_nfce" required maxLength={3} value={serieNfce}
                onChange={(e) => setSerieNfce(e.target.value)}
              />
            </div>
            <div className="form-linha">
              <label htmlFor="proximo_numero_nfce">Próximo número</label>
              <input
                id="proximo_numero_nfce" type="number" min={1} required
                value={proximoNumeroNfce} onChange={(e) => setProximoNumeroNfce(e.target.value)}
              />
              <span className="ajuda">Continue de onde o sistema anterior parou.</span>
            </div>
            <div className="form-linha">
              <label htmlFor="nfce_id_csc">ID do CSC <span className="exemplo-campo">ex.: 000001</span></label>
              <input
                id="nfce_id_csc" inputMode="numeric" maxLength={6} pattern="[0-9]{1,6}"
                required={!!dados.nfce_csc.trim()} value={dados.nfce_id_csc}
                onChange={(e) => atualizar("nfce_id_csc", e.target.value.replace(/\D/g, ""))}
              />
            </div>
            <div className="form-linha">
              <label htmlFor="nfce_csc">Código CSC</label>
              <input
                id="nfce_csc" autoComplete="off" spellCheck={false} minLength={16} maxLength={36}
                placeholder={cscConfigurado ? "Salvo — digite só para trocar" : "Cole o código gerado na SEFAZ"}
                value={dados.nfce_csc} onChange={(e) => atualizar("nfce_csc", e.target.value.trim())}
              />
              {cscConfigurado && <span className="ajuda">CSC salvo para o ID {dados.nfce_id_csc}.</span>}
            </div>
          </div>
          <TesteConexaoSefaz modelo={65} />
        </section>

        <section id="provedor" className="secao-config">
          <h2>Provedor de emissão</h2>
          <p className="ajuda">Quem conversa com a prefeitura em nome desta empresa.</p>
          <div className="grade-campos">
            <div className="form-linha campo-largo">
              <label htmlFor="provedor_emissao">Provedor</label>
              <select id="provedor_emissao" value={dados.provedor_emissao}
                onChange={(e) => atualizar("provedor_emissao", e.target.value)}>
                <option value="direto">Direto (auto — usa o endpoint próprio do município quando existir)</option>
                <option value="nacional">NFS-e Nacional (força o endpoint nacional genérico)</option>
                <option value="spedy">Spedy</option>
              </select>
            </div>
          </div>
          {dados.provedor_emissao === "spedy" && (
            <div className="subsecao-config">
              <h3>Dados cadastrais na Spedy</h3>
              <p className="ajuda">
                {spedyEmpresaId
                  ? `Já provisionada na Spedy (ID: ${spedyEmpresaId}).`
                  : "Ainda não provisionada — será provisionada na Spedy ao salvar."}
                {" "}Trocar certificado ou ambiente depois de provisionada exige reconfigurar o provedor manualmente.
              </p>
              <div className="grade-campos">
                <p className="ajuda campo-largo">Razão social e endereço enviados à Spedy vêm da seção Endereço.</p>
                {spedyEmpresaId && (
                  <label className="linha-checkbox" htmlFor="forcar_reprovisionamento">
                    <input
                      id="forcar_reprovisionamento" type="checkbox" checked={forcarReprovisionamento}
                      onChange={(e) => setForcarReprovisionamento(e.target.checked)}
                    />
                    <span>
                      Forçar reprovisionamento na Spedy — reaproveita o certificado já salvo e gera uma
                      chave nova. Use se a emissão começar a dar "Usuário não autenticado".
                    </span>
                  </label>
                )}
              </div>
            </div>
          )}
        </section>

        <details id="certificado" className="secao-config">
          <summary>
            <span className="resumo-secao">
              <h2>Certificado digital</h2>
              <span className="ajuda">
                {certificadoValidoAte
                  ? `Válido até ${new Date(certificadoValidoAte).toLocaleDateString("pt-BR")}`
                  : "Nenhum certificado válido cadastrado"}
              </span>
            </span>
            <span className="seta">▾</span>
          </summary>
          <p className="ajuda">Preencha os dois campos abaixo somente para trocar o certificado atual.</p>
          <div className="grade-campos">
            <div className="form-linha">
              <label htmlFor="senha_cert">Senha do novo certificado</label>
              <input id="senha_cert" type="password" value={dados.senha_certificado}
                onChange={(e) => atualizar("senha_certificado", e.target.value)} />
            </div>
            <div className="form-linha">
              <label htmlFor="pfx">Novo certificado (.pfx)</label>
              <input id="pfx" type="file" accept=".pfx"
                onChange={(e) => setPfx(e.target.files?.[0] ?? null)} />
            </div>
          </div>
        </details>

        <div className="barra-salvar">
          <button type="submit" disabled={enviando}>{enviando ? "Salvando…" : "Salvar configurações"}</button>
          {erro && <span className="erro" role="alert">{erro}</span>}
          {sucesso && <span className="aviso-ok" role="status">{sucesso}</span>}
        </div>
      </form>
    </div>
  );
}
