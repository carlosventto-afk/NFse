import { useEffect, useRef, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, FileSpreadsheet, XCircle } from "lucide-react";
import { confirmarCsv, previewCsv } from "../api/emissoes";
import { obterConfiguracao } from "../api/pedidosServico";
import type { ModoEmissao, ResultadoImportacaoCsv } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import { formatarInteiro, formatarMoeda, plural } from "../lib/formato";

// Por que uma linha da planilha nao vira nota, em palavras de quem opera.
const MOTIVOS: Array<{ chave: keyof ResultadoImportacaoCsv["ignoradas"]; titulo: string; explica: string }> = [
  {
    chave: "ja_emitida_anteriormente",
    titulo: "Já têm nota",
    explica: "A venda já virou nota numa importação anterior.",
  },
  {
    chave: "totalmente_estornada",
    titulo: "Estornadas por inteiro",
    explica: "A Stone devolveu todo o valor ao cliente; não sobrou o que faturar.",
  },
  {
    chave: "status_nao_aprovado",
    titulo: "Não aprovadas",
    explica: "O último status da venda na Stone não é “Aprovada”.",
  },
  {
    chave: "linha_invalida",
    titulo: "Com dado ilegível",
    explica: "Data, valor ou identificador da venda não puderam ser lidos.",
  },
];

function tamanhoLegivel(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(".", ",")} MB`;
}

export default function ImportarCsvPage() {
  const campoArquivo = useRef<HTMLInputElement>(null);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [arrastando, setArrastando] = useState(false);
  const [conferencia, setConferencia] = useState<ResultadoImportacaoCsv | null>(null);
  const [criadas, setCriadas] = useState<ResultadoImportacaoCsv | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [processando, setProcessando] = useState(false);
  // null = ainda carregando ou indisponivel: nesse caso nao prometemos "nada vai para a prefeitura".
  const [modo, setModo] = useState<ModoEmissao | null>(null);

  useEffect(() => {
    obterConfiguracao().then((c) => setModo(c.modo_emissao)).catch(() => setModo(null));
  }, []);
  const automatico = modo === "automatico";

  function escolher(novo: File | null) {
    setArquivo(novo);
    setConferencia(null);
    setCriadas(null);
    setErro(null);
  }

  function aoSoltar(evento: DragEvent<HTMLDivElement>) {
    evento.preventDefault();
    setArrastando(false);
    const solto = evento.dataTransfer.files?.[0];
    if (solto) escolher(solto);
  }

  async function conferir() {
    if (!arquivo) return;
    setErro(null);
    setCriadas(null);
    setProcessando(true);
    try {
      setConferencia(await previewCsv(arquivo));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível ler o arquivo");
    } finally {
      setProcessando(false);
    }
  }

  async function criarNotas() {
    if (!arquivo) return;
    setErro(null);
    setProcessando(true);
    try {
      setCriadas(await confirmarCsv(arquivo));
      setConferencia(null);
      setArquivo(null);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível criar as notas");
    } finally {
      setProcessando(false);
    }
  }

  const foraDaImportacao = conferencia
    ? Object.values(conferencia.ignoradas).reduce((soma, n) => soma + n, 0)
    : 0;

  return (
    <div className="pagina-emissao">
      <CabecalhoPagina
        titulo="Importar vendas da Stone"
        descricao="Envie o relatório de vendas do mês (.xlsx ou .csv). Você confere o que vai virar nota antes de criar qualquer coisa."
      />

      {criadas && (
        <div className="faixa faixa-ok" role="status">
          <CheckCircle2 size={20} aria-hidden="true" />
          <div>
            <strong>{plural(criadas.total_notas, "nota criada", "notas criadas")}, total {formatarMoeda(criadas.valor_total)}</strong>
            <p>
              {automatico
                ? "Elas já estão na fila e estão sendo enviadas à prefeitura."
                : modo === "manual"
                  ? "Elas estão aguardando emissão. Nada foi enviado à prefeitura ainda."
                  : "Veja a situação de cada uma em Pedidos de Serviço."}
            </p>
          </div>
          <Link
            to={automatico ? "/notas?documento=nfse&status=pendente" : "/pedidos-servico"}
            className="acao-texto botao-link faixa-acao"
          >
            {automatico ? "Acompanhar emissão" : modo === "manual" ? "Ver e emitir" : "Ver pedidos"}
          </Link>
        </div>
      )}

      {erro && (
        <div className="faixa faixa-erro" role="alert">
          <XCircle size={20} aria-hidden="true" />
          <div><strong>Não foi possível ler a planilha</strong><p>{erro}</p></div>
        </div>
      )}

      <div
        className={`zona-arquivo${arrastando ? " arrastando" : ""}${arquivo ? " escolhido" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setArrastando(true); }}
        onDragLeave={() => setArrastando(false)}
        onDrop={aoSoltar}
      >
        <span className="zona-arquivo-icone"><FileSpreadsheet size={22} aria-hidden="true" /></span>
        <div className="zona-arquivo-texto">
          {arquivo ? (
            <>
              <strong>{arquivo.name}</strong>
              <span>{tamanhoLegivel(arquivo.size)}</span>
            </>
          ) : (
            <>
              <strong>Arraste o relatório de vendas para cá</strong>
              <span>ou escolha o arquivo no computador</span>
            </>
          )}
        </div>
        <input
          ref={campoArquivo}
          type="file"
          accept=".xlsx,.csv"
          aria-label="Relatório de vendas da Stone"
          onChange={(e) => { escolher(e.target.files?.[0] ?? null); e.target.value = ""; }}
        />
        <button className="secundario" onClick={() => campoArquivo.current?.click()} disabled={processando}>
          {arquivo ? "Trocar arquivo" : "Escolher arquivo"}
        </button>
        {arquivo && !conferencia && (
          <button onClick={conferir} disabled={processando}>
            {processando ? "Conferindo…" : "Conferir planilha"}
          </button>
        )}
      </div>

      {conferencia && (
        <section style={{ marginTop: "1.25rem" }} aria-label="Conferência da planilha">
          {conferencia.total_notas === 0 ? (
            <div className="faixa faixa-atencao">
              <AlertTriangle size={20} aria-hidden="true" />
              <div>
                <strong>Nenhuma venda nova nesta planilha</strong>
                <p>Todas as linhas ficaram de fora. O motivo de cada uma está abaixo.</p>
              </div>
            </div>
          ) : foraDaImportacao > 0 ? (
            <div className="faixa faixa-atencao">
              <AlertTriangle size={20} aria-hidden="true" />
              <div>
                <strong>{plural(conferencia.total_notas, "venda pronta", "vendas prontas")} para virar nota</strong>
                <p>{plural(foraDaImportacao, "linha ficou", "linhas ficaram")} de fora. Confira o motivo antes de criar as notas.</p>
              </div>
            </div>
          ) : (
            <div className="faixa faixa-ok">
              <CheckCircle2 size={20} aria-hidden="true" />
              <div>
                <strong>Todas as {formatarInteiro(conferencia.total_notas)} vendas estão prontas para virar nota</strong>
                <p>Nenhuma linha ficou de fora.</p>
              </div>
            </div>
          )}

          <div className="conferencia">
            <div className="painel">
              <div className="painel-titulo"><h2>O que vai ser criado</h2></div>
              <div className="conferencia-numeros">
                <div className="conferencia-numero">
                  <span>Notas</span>
                  <strong>{formatarInteiro(conferencia.total_notas)}</strong>
                </div>
                <div className="conferencia-numero">
                  <span>Valor total</span>
                  <strong>{formatarMoeda(conferencia.valor_total)}</strong>
                </div>
              </div>
            </div>

            <div className="painel">
              <div className="painel-titulo"><h2>Linhas que ficaram de fora</h2></div>
              <ul className="lista-motivos" style={{ marginTop: "0.5rem" }}>
                {MOTIVOS.map((motivo) => {
                  const qtd = conferencia.ignoradas[motivo.chave] ?? 0;
                  return (
                    <li key={motivo.chave} className={qtd === 0 ? "zero" : undefined}>
                      <strong>{motivo.titulo}</strong>
                      <span className="explica">{motivo.explica}</span>
                      <span className={`qtd${qtd === 0 ? " zero" : ""}`}>{formatarInteiro(qtd)}</span>
                    </li>
                  );
                })}
              </ul>
            </div>
          </div>

          <div className="barra-confirmar">
            <button onClick={criarNotas} disabled={processando || conferencia.total_notas === 0}>
              {processando ? "Criando…" : `${automatico ? "Criar e emitir" : "Criar"} ${plural(conferencia.total_notas, "nota", "notas")}`}
            </button>
            <button className="secundario" onClick={() => escolher(null)} disabled={processando}>Cancelar</button>
            <span className="ajuda">
              {automatico
                ? "Modo automático: as notas são enviadas à prefeitura assim que forem criadas."
                : modo === "manual"
                  ? "As notas entram aguardando emissão; nada vai para a prefeitura até você emitir."
                  : "Se o modo de emissão for automático, as notas são enviadas assim que forem criadas."}
            </span>
          </div>
        </section>
      )}
    </div>
  );
}
