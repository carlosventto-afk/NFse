import { useEffect, useId, useRef, useState } from "react";
import { buscarMunicipios, obterMunicipio } from "../api/municipios";
import type { Municipio } from "../api/types";

interface Props {
  id: string;
  rotulo: string;
  // Código IBGE (7 dígitos) gravado no cadastro.
  codigo: string;
  aoEscolher: (municipio: Municipio | null) => void;
  obrigatorio?: boolean;
  ajuda?: string;
}

// Escolha do município pelo nome, no lugar de digitar o código do IBGE.
// Grava o código; a UF vem junto (a NF-e recusa UF que não bate com o município).
export default function CampoMunicipio({ id, rotulo, codigo, aoEscolher, obrigatorio, ajuda }: Props) {
  const [texto, setTexto] = useState("");
  const [opcoes, setOpcoes] = useState<Municipio[]>([]);
  const [aberto, setAberto] = useState(false);
  const [ativo, setAtivo] = useState(0);
  const [buscando, setBuscando] = useState(false);
  const idLista = useId();
  const ultimoCodigo = useRef<string | null>(null);

  // Mostra "Belém/PA" para o código que já vem do cadastro.
  useEffect(() => {
    if (!codigo) {
      ultimoCodigo.current = null;
      setTexto("");
      return;
    }
    if (codigo === ultimoCodigo.current) return;
    ultimoCodigo.current = codigo;
    obterMunicipio(codigo)
      .then((m) => setTexto(m ? `${m.nome}/${m.uf}` : `${codigo} (código não encontrado)`))
      .catch(() => setTexto(codigo));
  }, [codigo]);

  useEffect(() => {
    if (!aberto) return;
    const termo = texto.trim();
    if (termo.length < 2) {
      setOpcoes([]);
      return;
    }
    setBuscando(true);
    const espera = setTimeout(() => {
      buscarMunicipios(termo.replace(/\/[A-Za-z]{0,2}$/, ""))
        .then((lista) => {
          setOpcoes(lista);
          setAtivo(0);
        })
        .catch(() => setOpcoes([]))
        .finally(() => setBuscando(false));
    }, 250);
    return () => clearTimeout(espera);
  }, [texto, aberto]);

  function escolher(municipio: Municipio) {
    ultimoCodigo.current = municipio.codigo;
    setTexto(`${municipio.nome}/${municipio.uf}`);
    setAberto(false);
    aoEscolher(municipio);
  }

  function aoTeclar(evento: React.KeyboardEvent<HTMLInputElement>) {
    if (!aberto || opcoes.length === 0) return;
    if (evento.key === "ArrowDown") {
      evento.preventDefault();
      setAtivo((i) => Math.min(i + 1, opcoes.length - 1));
    } else if (evento.key === "ArrowUp") {
      evento.preventDefault();
      setAtivo((i) => Math.max(i - 1, 0));
    } else if (evento.key === "Enter") {
      evento.preventDefault();
      escolher(opcoes[ativo]);
    } else if (evento.key === "Escape") {
      setAberto(false);
    }
  }

  return (
    <div className="form-linha campo-municipio">
      <label htmlFor={id}>
        {rotulo}
        {codigo && <span className="exemplo-campo">IBGE {codigo}</span>}
      </label>
      <input
        id={id}
        role="combobox"
        aria-expanded={aberto && opcoes.length > 0}
        aria-controls={idLista}
        aria-autocomplete="list"
        autoComplete="off"
        placeholder="Digite o nome da cidade"
        required={obrigatorio}
        value={texto}
        onChange={(e) => {
          setTexto(e.target.value);
          setAberto(true);
          if (!e.target.value.trim()) aoEscolher(null);
        }}
        onFocus={() => setAberto(true)}
        onBlur={() => setTimeout(() => setAberto(false), 150)}
        onKeyDown={aoTeclar}
      />
      {ajuda && <span className="ajuda">{ajuda}</span>}
      {aberto && texto.trim().length >= 2 && (
        <ul id={idLista} role="listbox" className="lista-municipios">
          {opcoes.map((m, i) => (
            <li key={m.codigo} role="option" aria-selected={i === ativo}>
              <button type="button" tabIndex={-1} onMouseDown={(e) => e.preventDefault()} onClick={() => escolher(m)}>
                {m.nome}<span>{m.uf}</span>
              </button>
            </li>
          ))}
          {!buscando && opcoes.length === 0 && <li className="lista-vazia">Nenhuma cidade com esse nome</li>}
        </ul>
      )}
    </div>
  );
}
