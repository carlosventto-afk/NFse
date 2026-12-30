import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { confirmarDestinatarioEntrada } from "../api/documentosEntrada";
import LogoVTR from "../components/LogoVTR";

/** Pagina publica: o dono do e-mail abre o link recebido e confirma que recebe e guarda os XMLs. */
export default function ConfirmarDestinatarioPage() {
  const [parametros] = useSearchParams();
  const token = parametros.get("token") ?? "";
  const [estado, setEstado] = useState<"aguardando" | "confirmando" | "ok" | "erro">(token ? "aguardando" : "erro");
  const [mensagem, setMensagem] = useState(token ? "" : "Link inválido (sem token).");

  // So confirma no clique: um leitor de e-mail que abra o link sozinho nao pode confirmar por ninguem.
  function confirmar() {
    setEstado("confirmando");
    confirmarDestinatarioEntrada(token)
      .then(() => setEstado("ok"))
      .catch((e) => {
        setMensagem(e instanceof Error ? e.message : "Não foi possível confirmar.");
        setEstado("erro");
      });
  }

  return (
    <div className="tela-auth">
      <div className="cartao">
        <div className="marca-auth"><LogoVTR tamanho={26} /><span className="wordmark">VTR</span> NFS-e</div>
        {estado === "aguardando" && (
          <>
            <h1>Confirmar recebimento dos XMLs</h1>
            <p>
              Este e-mail foi indicado para receber e guardar os XMLs de NF-e e CT-e de entrada de uma empresa. Só confirme se você
              reconhece o pedido e vai guardar os arquivos (a guarda legal é de 5 anos).
            </p>
            <button type="button" onClick={confirmar}>Confirmar</button>
          </>
        )}
        {estado === "confirmando" && <p role="status">Confirmando…</p>}
        {estado === "ok" && (
          <>
            <h1>E-mail confirmado</h1>
            <p>
              A partir de agora este e-mail recebe os XMLs de NF-e e CT-e de entrada da empresa. O sistema os guarda só por um
              tempo e depois os apaga: guarde os arquivos que chegarem (a guarda legal é de 5 anos).
            </p>
          </>
        )}
        {estado === "erro" && <p className="erro" role="alert">{mensagem}</p>}
      </div>
    </div>
  );
}
