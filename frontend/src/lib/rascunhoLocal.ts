import type { DadosFormNfe } from "../api/types";

// Copia local (localStorage) do preenchimento da tela de emissao: sobrevive a
// queda de internet, aba fechada e computador desligado. Uma chave por
// rascunho, para duas notas nunca se sobrescreverem. Navegador sem
// localStorage (modo privado, cota cheia): tudo vira no-op e a tela segue
// funcionando, so sem salvamento local.

export interface CopiaLocal {
  salvo_em: string;
  dados: DadosFormNfe;
  // pendente: ha alteracao ainda nao enviada ao servidor; base: o
  // atualizado_em do servidor (relogio do servidor) em que a copia se apoia.
  // Juntos dispensam comparar o relogio do navegador com o do servidor.
  pendente?: boolean;
  base?: string | null;
}

export function chaveRascunho(
  empresaId: string, usuarioId: string, modelo: 55 | 65, rascunhoId: string | "novo",
): string {
  return `nfe.rascunho.${empresaId}.${usuarioId}.${modelo}.${rascunhoId}`;
}

export function lerLocal(chave: string): CopiaLocal | null {
  try {
    const bruto = localStorage.getItem(chave);
    if (!bruto) return null;
    const copia = JSON.parse(bruto) as CopiaLocal;
    return copia && copia.dados && copia.salvo_em ? copia : null;
  } catch {
    return null;
  }
}

export function gravarLocal(
  chave: string, dados: DadosFormNfe, extra: { pendente?: boolean; base?: string | null } = {},
): void {
  try {
    localStorage.setItem(chave, JSON.stringify({ salvo_em: new Date().toISOString(), dados, ...extra }));
  } catch {
    // sem localStorage: segue sem copia local
  }
}

export function apagarLocal(chave: string): void {
  try {
    localStorage.removeItem(chave);
  } catch {
    // idem
  }
}

// A copia local deve vencer a do servidor? Com a marca "pendente", vence se
// o servidor nao mudou desde a base dela; copia antiga (sem a marca) ou
// servidor alterado por outra pessoa: o mais novo pelo horario vence.
export function copiaLocalVence(copia: CopiaLocal, atualizadoEmServidor: string): boolean {
  if (copia.pendente === false) return false;
  if (copia.pendente && (!copia.base || copia.base === atualizadoEmServidor)) return true;
  return new Date(copia.salvo_em) > new Date(atualizadoEmServidor);
}

// Formulario sem nada escolhido nao vale uma faixa de "nota nao emitida".
export function formularioVazio(dados: DadosFormNfe): boolean {
  return !dados.cliente_id && !dados.informacoes_complementares?.trim()
    && dados.itens.every((item) => !item.produto_id);
}
