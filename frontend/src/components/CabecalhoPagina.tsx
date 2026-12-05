import type { ReactNode } from "react";

/** Cabecalho de tela no padrao Acumatica: titulo a esquerda, acoes da tela
 * a direita (texto com icone), descricao opcional embaixo. */
export default function CabecalhoPagina({
  titulo,
  descricao,
  acoes,
}: {
  titulo: string;
  descricao?: ReactNode;
  acoes?: ReactNode;
}) {
  return (
    <div className="cabecalho-pagina">
      <div className="cabecalho-pagina-linha">
        <h1>{titulo}</h1>
        {acoes && <div className="cabecalho-acoes">{acoes}</div>}
      </div>
      {descricao && <p className="cabecalho-pagina-sub">{descricao}</p>}
    </div>
  );
}
