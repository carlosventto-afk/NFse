import { useEffect, useState } from "react";
import { Navigate, useLocation, useSearchParams } from "react-router-dom";
import { obterEmpresaAtiva } from "../api/empresas";
import type { EmpresaAtiva } from "../api/types";
import CabecalhoPagina from "../components/CabecalhoPagina";
import { documentoAtivo, documentosDisponiveis, ROTULOS_DOCUMENTO, type Documento } from "../lib/documentos";
import EmissoesPage from "./EmissoesPage";
import NotasNfePage from "./NotasNfePage";

/** Gestao de notas: uma aba por documento (NFS-e, NF-e, NFC-e). Cada aba e a
 * lista completa daquele documento; a barra de documento vai como prop para
 * a lista desenhar logo abaixo do cabecalho. */
export default function GestaoNotasPage() {
  const [parametros, setParametros] = useSearchParams();
  // undefined = carregando; null = falhou (mostra os tres documentos).
  const [empresa, setEmpresa] = useState<EmpresaAtiva | null | undefined>(undefined);

  useEffect(() => {
    let cancelado = false;
    obterEmpresaAtiva()
      .then((dados) => { if (!cancelado) setEmpresa(dados); })
      .catch(() => { if (!cancelado) setEmpresa(null); });
    return () => { cancelado = true; };
  }, []);

  const param = parametros.get("documento");
  const disponiveis = documentosDisponiveis(empresa ?? null);
  // Enquanto a empresa carrega so abre a aba pedida no endereco; sem ela,
  // espera: abrir a NFS-e e trocar depois faria a lista errada piscar.
  if (empresa === undefined && !disponiveis.some((d) => d === param)) {
    return (
      <div>
        <CabecalhoPagina titulo="Gestão de notas" />
        <div className="grade-vazia">Carregando notas…</div>
      </div>
    );
  }
  const ativo = documentoAtivo(param, disponiveis);

  // Trocar de documento zera os filtros da aba anterior (situacao etc.).
  const escolher = (doc: Documento) => setParametros({ documento: doc });

  const abas = disponiveis.length > 1 ? (
    <div className="abas abas-documento" role="tablist" aria-label="Documento">
      {disponiveis.map((doc) => (
        <button key={doc} role="tab" className="aba" aria-selected={doc === ativo} onClick={() => escolher(doc)}>
          {ROTULOS_DOCUMENTO[doc]}
        </button>
      ))}
    </div>
  ) : undefined;

  if (ativo === "nfse") return <EmissoesPage abasDocumento={abas} />;
  const modelo = ativo === "nfce" ? 65 : 55;
  return <NotasNfePage key={modelo} modelo={modelo} abasDocumento={abas} />;
}

/** Endereco antigo: leva para a aba do documento mantendo os demais
 * parametros (ex.: /emissoes?status=rejeitada vindo do Painel). */
export function RedirecionarParaNotas({ documento }: { documento: Documento }) {
  const { search } = useLocation();
  const parametros = new URLSearchParams(search);
  parametros.delete("documento");
  const resto = parametros.toString();
  return <Navigate to={`/notas?documento=${documento}${resto ? `&${resto}` : ""}`} replace />;
}
