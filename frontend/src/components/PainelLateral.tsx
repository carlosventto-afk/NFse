import { useEffect, useRef, type FormEvent, type ReactNode, type RefObject } from "react";
import { X } from "lucide-react";

/** Registro aberto numa gaveta a direita, sobre a lista: quem edita nao
 * perde de vista de onde veio. Corpo rola; rodape com as acoes fica fixo.
 * Quando `aoEnviar` e passado, o painel inteiro e um <form>. */
export default function PainelLateral({
  titulo,
  subtitulo,
  aoFechar,
  aoEnviar,
  rodape,
  children,
}: {
  titulo: string;
  subtitulo?: ReactNode;
  aoFechar: () => void;
  aoEnviar?: (evento: FormEvent) => void;
  rodape?: ReactNode;
  children: ReactNode;
}) {
  const caixa = useRef<HTMLElement>(null);
  // Quem usa o painel costuma passar `aoFechar` como função nova a cada render
  // (a cada tecla digitada). Guardada numa ref, ela não refaz os efeitos abaixo.
  const aoFecharAtual = useRef(aoFechar);
  aoFecharAtual.current = aoFechar;

  useEffect(() => {
    function aoTeclar(evento: KeyboardEvent) {
      if (evento.key === "Escape") aoFecharAtual.current();
    }
    document.addEventListener("keydown", aoTeclar);
    return () => document.removeEventListener("keydown", aoTeclar);
  }, []);

  useEffect(() => {
    // Primeiro campo recebe o foco só ao abrir -- nunca durante a digitação.
    const primeiro = caixa.current?.querySelector<HTMLElement>("input, select, textarea");
    primeiro?.focus();
  }, []);

  const conteudo = (
    <>
      <header className="lateral-cabecalho">
        <div>
          <h2>{titulo}</h2>
          {subtitulo && <p>{subtitulo}</p>}
        </div>
        <button type="button" className="modal-fechar" onClick={aoFechar} aria-label="Fechar">
          <X size={18} />
        </button>
      </header>
      <div className="lateral-corpo">{children}</div>
      {rodape && <footer className="lateral-rodape">{rodape}</footer>}
    </>
  );

  return (
    <div className="lateral-fundo" onMouseDown={(e) => { if (e.target === e.currentTarget) aoFechar(); }}>
      {aoEnviar ? (
        <form ref={caixa as RefObject<HTMLFormElement>} className="lateral" role="dialog" aria-modal="true" aria-label={titulo} onSubmit={aoEnviar}>
          {conteudo}
        </form>
      ) : (
        <aside ref={caixa} className="lateral" role="dialog" aria-modal="true" aria-label={titulo}>
          {conteudo}
        </aside>
      )}
    </div>
  );
}
