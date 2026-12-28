export const ROTULOS_STATUS: Record<string, string> = {
  aguardando_emissao: "Aguardando emissão",
  pendente: "Em processamento",
  autorizada: "Autorizada",
  rejeitada: "Rejeitada",
  cancelada: "Cancelada",
  recusado: "Recusado",
  cancelamento_pendente: "Cancelamento pendente",
  erro_cancelamento: "Erro no cancelamento",
  aguardando_confirmacao: "Aguardando confirmação",
  cancelamento_aguardando_confirmacao: "Cancel. aguardando confirmação",
};

export const CLASSES_PILULA: Record<string, string> = {
  aguardando_emissao: "rascunho",
  autorizada: "autorizada",
  rejeitada: "rejeitada",
  erro_cancelamento: "rejeitada",
  cancelada: "cancelada",
  recusado: "cancelada",
  pendente: "pendente",
  cancelamento_pendente: "pendente",
  aguardando_confirmacao: "pendente",
  cancelamento_aguardando_confirmacao: "pendente",
};

// Cores hexadecimais equivalentes as classes de pilula (CSS var no
// index.css), usadas onde nao da pra aplicar classe (graficos, regua dos
// tiles). A cor diz QUEM precisa agir: ambar = voce (emitir), azul = a
// nota esta em processamento no provedor/prefeitura, vermelho = corrigir, verde = pronto, cinza =
// encerrada.
export const CORES_STATUS: Record<string, string> = {
  aguardando_emissao: "#c27b0e",
  autorizada: "#2a8a55",
  rejeitada: "#c53a3f",
  erro_cancelamento: "#c53a3f",
  cancelada: "#7c8a90",
  recusado: "#7c8a90",
  pendente: "#0b6a88",
  cancelamento_pendente: "#0b6a88",
  aguardando_confirmacao: "#0b6a88",
  cancelamento_aguardando_confirmacao: "#0b6a88",
};
