import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { atualizarRascunhoNfe, criarRascunhoNfe, obterRascunhoNfe } from "../api/rascunhosNfe";
import type { DadosFormNfe } from "../api/types";
import { useAuth } from "../context/AuthContext";
import { apagarLocal, chaveRascunho, copiaLocalVence, gravarLocal, lerLocal } from "../lib/rascunhoLocal";

const ESPERA_LOCAL_MS = 2000;
const INTERVALO_SERVIDOR_MS = 30000;

// livre: nota sem rascunho no servidor (so a copia local ".novo");
// salvo: servidor em dia; pendente: ha alteracao ainda nao enviada (ou a
// ultima tentativa falhou -- a copia local garante o digitado);
// sumiu: o rascunho foi emitido ou excluido por outra pessoa.
export type EstadoRascunho = "livre" | "salvo" | "pendente" | "sumiu";

export interface CargaRascunho {
  dados: DadosFormNfe;
  origem: "servidor" | "local_mais_novo";
}

export interface RascunhoNfeControle {
  estado: EstadoRascunho;
  rascunhoId: string | null;
  salvoEm: Date | null;
  carregar(): Promise<CargaRascunho | null>;
  registrar(dados: DadosFormNfe, resumo: string): void;
  salvarNoServidor(): Promise<void>;
  salvarComoNovo(): Promise<void>;
  descartarLocal(): void;
  desvincular(): void;
  encerrar(): void;
}

function eh404(e: unknown): boolean {
  return e instanceof ApiError && e.status === 404;
}

export function useRascunhoNfe(modelo: 55 | 65, rascunhoIdInicial: string | null): RascunhoNfeControle {
  const { payload } = useAuth();
  const empresaId = payload?.empresa_id ?? "sem-empresa";
  const usuarioId = payload?.sub ?? "anonimo";

  const [estado, setEstado] = useState<EstadoRascunho>("livre");
  const [rascunhoId, setRascunhoId] = useState<string | null>(rascunhoIdInicial);
  const [salvoEm, setSalvoEm] = useState<Date | null>(null);

  // Refs: os timers precisam do valor atual, nao do capturado no render.
  const idRef = useRef<string | null>(rascunhoIdInicial);
  const estadoRef = useRef<EstadoRascunho>("livre");
  const dadosRef = useRef<DadosFormNfe | null>(null);
  const resumoRef = useRef("");
  const alteradoRef = useRef(false);
  const timerLocalRef = useRef<number | null>(null);
  // atualizado_em do servidor em que o formulario se apoia.
  const baseRef = useRef<string | null>(null);

  const chave = useCallback(
    (id: string | null) => chaveRascunho(empresaId, usuarioId, modelo, id ?? "novo"),
    [empresaId, usuarioId, modelo],
  );

  const mudarEstado = useCallback((novo: EstadoRascunho) => {
    estadoRef.current = novo;
    setEstado(novo);
  }, []);

  const mudarId = useCallback((novo: string | null) => {
    idRef.current = novo;
    setRascunhoId(novo);
  }, []);

  const cancelarTimerLocal = () => {
    if (timerLocalRef.current !== null) {
      window.clearTimeout(timerLocalRef.current);
      timerLocalRef.current = null;
    }
  };

  const gravarAgora = useCallback(() => {
    cancelarTimerLocal();
    if (dadosRef.current) {
      gravarLocal(chave(idRef.current), dadosRef.current, {
        pendente: alteradoRef.current, base: baseRef.current,
      });
    }
  }, [chave]);

  const enviarAtualizacao = useCallback(async () => {
    const id = idRef.current;
    if (!id || !dadosRef.current || estadoRef.current === "sumiu") return;
    alteradoRef.current = false;
    try {
      const enviado = dadosRef.current;
      const salvo = await atualizarRascunhoNfe(id, modelo, enviado, resumoRef.current);
      if (idRef.current !== id) return;
      baseRef.current = salvo.atualizado_em;
      setSalvoEm(new Date());
      if (alteradoRef.current) {
        mudarEstado("pendente");
      } else {
        gravarLocal(chave(id), enviado, { pendente: false, base: salvo.atualizado_em });
        mudarEstado("salvo");
      }
    } catch (e) {
      alteradoRef.current = true;
      if (idRef.current !== id) return;
      mudarEstado(eh404(e) ? "sumiu" : "pendente");
      if (!eh404(e)) throw e;
    }
  }, [modelo, chave, mudarEstado]);

  // Sincronizacao periodica com o servidor, so para rascunho ja salvo la.
  useEffect(() => {
    if (!rascunhoId || estado === "sumiu") return;
    const intervalo = window.setInterval(() => {
      if (alteradoRef.current) enviarAtualizacao().catch(() => undefined);
    }, INTERVALO_SERVIDOR_MS);
    return () => window.clearInterval(intervalo);
  }, [rascunhoId, estado, enviarAtualizacao]);

  // Fechar a aba dentro dos 2 s de espera nao perde a ultima alteracao.
  useEffect(() => {
    const aoSair = () => {
      if (timerLocalRef.current !== null) gravarAgora();
    };
    window.addEventListener("beforeunload", aoSair);
    return () => {
      window.removeEventListener("beforeunload", aoSair);
      aoSair();
    };
  }, [gravarAgora]);

  const carregar = useCallback(async (): Promise<CargaRascunho | null> => {
    const id = rascunhoIdInicial;
    if (!id) return null;
    const local = lerLocal(chave(id));
    try {
      const remoto = await obterRascunhoNfe(id);
      baseRef.current = remoto.atualizado_em;
      setSalvoEm(new Date(remoto.atualizado_em));
      if (local && copiaLocalVence(local, remoto.atualizado_em)) {
        dadosRef.current = local.dados;
        alteradoRef.current = true;
        mudarEstado("pendente");
        return { dados: local.dados, origem: "local_mais_novo" };
      }
      mudarEstado("salvo");
      return { dados: remoto.dados, origem: "servidor" };
    } catch (e) {
      if (eh404(e)) {
        mudarEstado("sumiu");
        if (local) {
          dadosRef.current = local.dados;
          return { dados: local.dados, origem: "local_mais_novo" };
        }
        return null;
      }
      // Sem rede: continua com a copia local, se houver.
      if (local) {
        dadosRef.current = local.dados;
        alteradoRef.current = true;
        baseRef.current = local.base ?? null;
        mudarEstado("pendente");
        return { dados: local.dados, origem: "local_mais_novo" };
      }
      // Sem o rascunho nem copia: a tela nao fica ligada a ele, senao um
      // formulario em branco sobrescreveria (ou emitiria e apagaria) o
      // rascunho de outra pessoa.
      mudarId(null);
      throw e;
    }
  }, [rascunhoIdInicial, chave, mudarEstado, mudarId]);

  const registrar = useCallback((dados: DadosFormNfe, resumo: string) => {
    dadosRef.current = dados;
    resumoRef.current = resumo;
    alteradoRef.current = true;
    if (idRef.current && estadoRef.current === "salvo") mudarEstado("pendente");
    cancelarTimerLocal();
    timerLocalRef.current = window.setTimeout(gravarAgora, ESPERA_LOCAL_MS);
  }, [gravarAgora, mudarEstado]);

  const criarNovo = useCallback(async (chaveAntiga: string) => {
    if (!dadosRef.current) return;
    alteradoRef.current = false;
    const enviado = dadosRef.current;
    const criado = await criarRascunhoNfe(modelo, enviado, resumoRef.current);
    baseRef.current = criado.atualizado_em;
    // A copia local passa para a chave do rascunho criado.
    gravarLocal(chave(criado.id), enviado, { pendente: alteradoRef.current, base: criado.atualizado_em });
    apagarLocal(chaveAntiga);
    mudarId(criado.id);
    setSalvoEm(new Date(criado.atualizado_em));
    mudarEstado(alteradoRef.current ? "pendente" : "salvo");
  }, [modelo, chave, mudarId, mudarEstado]);

  const salvarNoServidor = useCallback(async () => {
    gravarAgora();
    if (!idRef.current) {
      await criarNovo(chave(null));
      return;
    }
    await enviarAtualizacao();
  }, [gravarAgora, criarNovo, chave, enviarAtualizacao]);

  const salvarComoNovo = useCallback(async () => {
    gravarAgora();
    await criarNovo(chave(idRef.current));
  }, [gravarAgora, criarNovo, chave]);

  const descartarLocal = useCallback(() => {
    cancelarTimerLocal();
    apagarLocal(chave(idRef.current));
    dadosRef.current = null;
    alteradoRef.current = false;
    baseRef.current = null;
    // Descartado ou emitido: a tela deixa de estar ligada a um rascunho.
    mudarId(null);
    mudarEstado("livre");
    setSalvoEm(null);
  }, [chave, mudarId, mudarEstado]);

  // Depois de um 409 na emissao: a nota deixa de estar ligada ao rascunho;
  // o digitado continua na copia ".novo".
  const desvincular = useCallback(() => {
    cancelarTimerLocal();
    const antiga = chave(idRef.current);
    mudarId(null);
    mudarEstado("livre");
    baseRef.current = null;
    if (dadosRef.current) gravarLocal(chave(null), dadosRef.current, { pendente: true });
    if (antiga !== chave(null)) apagarLocal(antiga);
  }, [chave, mudarId, mudarEstado]);

  // Antes de emitir: grava ja a copia local (se a emissao falhar e a aba for
  // fechada, nada se perde) e cancela a gravacao atrasada, que recriaria a
  // copia depois de uma emissao bem-sucedida. O sucesso apaga a copia via
  // descartarLocal; a falha mantem tudo como estava, inclusive a marca de
  // alteracao para a sincronizacao.
  const encerrar = useCallback(() => {
    gravarAgora();
  }, [gravarAgora]);

  return {
    estado, rascunhoId, salvoEm,
    carregar, registrar, salvarNoServidor, salvarComoNovo, descartarLocal, desvincular, encerrar,
  };
}
