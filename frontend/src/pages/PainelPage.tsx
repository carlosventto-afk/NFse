import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { buscarResumoDashboard } from "../api/dashboard";
import type { DashboardResumo, GrupoResumo } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import { corPorChave, CORES_BANDEIRA, CORES_TIPO_PRODUTO } from "../lib/cores";
import {
  formatarInteiro, formatarMesAno, formatarMoeda, plural, ultimosMeses,
} from "../lib/formato";

const COMPACTO = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });

function formatarDiaMes(iso: string): string {
  const [, mes, dia] = iso.split("-");
  return `${dia}/${mes}`;
}

function somaStatus(grupos: GrupoResumo[], chaves: string[]): number {
  return grupos.filter((g) => g.chave && chaves.includes(g.chave)).reduce((s, g) => s + g.quantidade, 0);
}

interface TileProps {
  valor: string;
  rotulo: string;
  tom?: "tom-ok" | "tom-acao" | "tom-sefin" | "tom-erro";
  // o tom so acende quando o numero pede atencao: zero fica neutro
  ativo?: boolean;
  para?: string;
  compacto?: boolean;
}

function Tile({ valor, rotulo, tom, ativo = true, para, compacto }: TileProps) {
  const classe = `tile${tom && ativo ? ` ${tom}` : ""}`;
  const conteudo = (
    <>
      <span className={`tile-valor${compacto ? " compacto" : ""}`}>{valor}</span>
      <span className="tile-rotulo">{rotulo}</span>
    </>
  );
  return para ? (
    <Link to={para} className={classe} title={`Ver ${rotulo.toLowerCase()} na lista de emissões`}>
      {conteudo}
    </Link>
  ) : (
    <div className={classe}>{conteudo}</div>
  );
}

function BlocoResumo({
  titulo, grupos, corPara, rotuloPara,
}: {
  titulo: string;
  grupos: GrupoResumo[];
  corPara: (chave: string | null) => string;
  rotuloPara: (chave: string | null) => string;
}) {
  const ordenados = [...grupos].sort((a, b) => Number(b.valor) - Number(a.valor));
  const maiorValor = Math.max(1, ...ordenados.map((g) => Number(g.valor)));

  return (
    <section className="painel">
      <div className="painel-titulo"><h2>{titulo}</h2></div>
      <div className="painel-corpo">
        {ordenados.length === 0 ? (
          <p className="ajuda">Sem vendas nessa competência.</p>
        ) : (
          <ul className="lista-resumo">
            {ordenados.map((grupo) => (
              <li key={grupo.chave ?? "—"} className="linha-resumo">
                <div className="linha-resumo-rotulo">
                  <span className="ponto-cor" style={{ background: corPara(grupo.chave) }} />
                  <span>{rotuloPara(grupo.chave)}</span>
                  <span className="linha-resumo-qtd">{formatarInteiro(grupo.quantidade)}</span>
                </div>
                <span className="linha-resumo-valor">{formatarMoeda(grupo.valor)}</span>
                <div className="barra-resumo-trilho">
                  <div
                    className="barra-resumo-preenchimento"
                    style={{ width: `${(Number(grupo.valor) / maiorValor) * 100}%`, background: corPara(grupo.chave) }}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function TooltipDiario({ active, payload }: {
  active?: boolean;
  payload?: Array<{ payload: DashboardResumo["serie_diaria"][number] }>;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const ponto = payload[0].payload;
  return (
    <div className="tooltip-grafico">
      <strong>{formatarDiaMes(ponto.data)}</strong>
      <div className="num">{formatarMoeda(ponto.valor)}</div>
      <div className="ajuda">{plural(ponto.quantidade, "nota", "notas")}</div>
    </div>
  );
}

const MESES = ultimosMeses(13);

export default function PainelPage() {
  const [mes, setMes] = useState(MESES[0]);
  const [resumo, setResumo] = useState<DashboardResumo | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback((competencia: string) => {
    let cancelado = false;
    setCarregando(true);
    setErro(null);
    buscarResumoDashboard(`${competencia}-01`)
      .then((dados) => { if (!cancelado) setResumo(dados); })
      .catch((e) => { if (!cancelado) setErro(e instanceof Error ? e.message : "Não foi possível carregar o painel"); })
      .finally(() => { if (!cancelado) setCarregando(false); });
    return () => { cancelado = true; };
  }, []);

  useEffect(() => carregar(mes), [mes, carregar]);

  const porStatus = resumo?.por_status ?? [];
  const aguardando = somaStatus(porStatus, ["aguardando_emissao"]);
  const processando = somaStatus(porStatus, [
    "pendente", "cancelamento_pendente", "aguardando_confirmacao", "cancelamento_aguardando_confirmacao",
  ]);
  const rejeitadas = somaStatus(porStatus, ["rejeitada"]);
  const autorizadas = somaStatus(porStatus, ["autorizada"]);

  return (
    <div>
      <CabecalhoPagina
        titulo="Painel"
        acoes={
          <>
            <label htmlFor="mes_competencia" className="ajuda">Competência</label>
            <select id="mes_competencia" value={mes} onChange={(e) => setMes(e.target.value)}>
              {MESES.map((m) => <option key={m} value={m}>{formatarMesAno(m)}</option>)}
            </select>
            <button className="acao-texto" onClick={() => carregar(mes)} disabled={carregando}>
              <RefreshCw size={16} aria-hidden="true" />
              {carregando ? "Atualizando" : "Atualizar"}
            </button>
          </>
        }
      />

      {erro && (
        <div className="faixa faixa-erro" role="alert">
          <div><strong>Não foi possível carregar o painel</strong><p>{erro}</p></div>
        </div>
      )}

      {resumo && (
        <>
          <div className="tiles">
            <Tile valor={formatarInteiro(resumo.total_notas)} rotulo="Notas na competência" para="/notas?documento=nfse" />
            <Tile valor={formatarMoeda(resumo.valor_total)} rotulo="Valor total" compacto />
            <Tile
              valor={formatarInteiro(aguardando)} rotulo="Aguardando emissão"
              tom="tom-acao" ativo={aguardando > 0} para="/notas?documento=nfse&status=aguardando_emissao"
            />
            <Tile
              valor={formatarInteiro(processando)} rotulo="Em processamento"
              tom="tom-sefin" ativo={processando > 0} para="/notas?documento=nfse&status=pendente"
            />
            <Tile
              valor={formatarInteiro(rejeitadas)} rotulo="Rejeitadas"
              tom="tom-erro" ativo={rejeitadas > 0} para="/notas?documento=nfse&status=rejeitada"
            />
            <Tile
              valor={formatarInteiro(autorizadas)} rotulo="Autorizadas"
              tom="tom-ok" ativo={autorizadas > 0} para="/notas?documento=nfse&status=autorizada"
            />
          </div>

          <div className="painel-colunas">
            <section className="painel">
              <div className="painel-titulo">
                <h2>Valores por dia de venda</h2>
                <span className="ajuda">{formatarMesAno(mes)}</span>
              </div>
              <div className="painel-corpo">
                {resumo.serie_diaria.length === 0 ? (
                  <p className="ajuda">Sem vendas com data registrada nessa competência.</p>
                ) : (
                  <ResponsiveContainer width="100%" height={320}>
                    <BarChart
                      data={resumo.serie_diaria.map((p) => ({ ...p, valorNumerico: Number(p.valor) }))}
                      margin={{ top: 8, right: 4, left: 0, bottom: 0 }}
                    >
                      <CartesianGrid vertical={false} stroke="#e6ebee" />
                      <XAxis
                        dataKey="data" tickFormatter={formatarDiaMes} interval="preserveStartEnd" minTickGap={18}
                        stroke="#5a6a71" fontSize={12} tickLine={false} axisLine={false}
                      />
                      <YAxis
                        tickFormatter={(v: number) => COMPACTO.format(v)}
                        stroke="#5a6a71" fontSize={12} tickLine={false} axisLine={false} width={44}
                      />
                      <Tooltip content={<TooltipDiario />} cursor={{ fill: "#eef4f6" }} />
                      <Bar dataKey="valorNumerico" fill="#0b6a88" radius={[2, 2, 0, 0]} maxBarSize={28} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            </section>

            <div className="painel-coluna">
              <BlocoResumo
                titulo="Por forma de pagamento" grupos={resumo.por_tipo_produto}
                corPara={(chave) => corPorChave(CORES_TIPO_PRODUTO, chave)}
                rotuloPara={(chave) => chave ?? "—"}
              />
              <BlocoResumo
                titulo="Por bandeira" grupos={resumo.por_bandeira}
                corPara={(chave) => corPorChave(CORES_BANDEIRA, chave)}
                rotuloPara={(chave) => chave ?? "Sem bandeira"}
              />
            </div>
          </div>
        </>
      )}
    </div>
  );
}
