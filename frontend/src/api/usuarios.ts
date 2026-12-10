import { apiFetchJson } from "./client";

export interface UsuarioCriado {
  id: string;
  email: string;
  plano_id: string | null;
}

export function criarUsuario(email: string, senha: string, planoId: string): Promise<UsuarioCriado> {
  return apiFetchJson<UsuarioCriado>("/api/usuarios", "POST", { email, senha, plano_id: planoId });
}

// Troca o plano (limite de empresas) de um usuário que já existe.
export function vincularPlano(email: string, planoId: string): Promise<UsuarioCriado> {
  return apiFetchJson<UsuarioCriado>("/api/usuarios/plano", "PUT", { email, plano_id: planoId });
}
