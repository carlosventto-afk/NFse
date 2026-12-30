from app.main import app


def test_todas_as_rotas_esperadas_estao_registradas():
    caminhos = set()
    for rota in app.routes:
        if hasattr(rota, "path"):
            caminhos.add(rota.path)
        elif type(rota).__name__ == "_IncludedRouter":
            for contexto in rota.effective_route_contexts():
                caminhos.add(contexto.path)

    esperadas = {
        "/health",
        "/api/auth/login",
        "/api/auth/empresas",
        "/api/auth/eu",
        "/api/auth/trocar-empresa",
        "/api/auth/esqueci-senha",
        "/api/auth/redefinir-senha",
        "/api/convites",
        "/api/convites/aceitar",
        "/api/clientes",
        "/api/clientes/{cliente_id}",
        "/api/modelos-descricao",
        "/api/modelos-descricao/{modelo_id}",
        "/api/formas-pagamento",
        "/api/formas-pagamento/{forma_id}",
        "/api/pedidos-servico",
        "/api/pedidos-servico/configuracao",
        "/api/pedidos-servico/aprovar",
        "/api/pedidos-servico/recusar",
        "/api/pedidos-servico/reabrir",
        "/api/pedidos-servico/{pedido_id}",
        "/api/empresas",
        "/api/empresas/mim",
        "/api/empresas/ativa",
        "/api/empresas/numeracao",
        "/api/empresas/numeracao-nfe",
        "/api/empresas/numeracao-nfce",
        "/api/empresas/nfstock",
        "/api/empresas/nfstock/reenviar",
        "/api/empresas/nfstock/historico",
        "/api/documentos-entrada/destinatarios",
        "/api/documentos-entrada/destinatarios/{destinatario_id}",
        "/api/documentos-entrada/destinatarios/confirmar",
        "/api/documentos-entrada/config",
        "/api/documentos-entrada/resumo",
        "/api/documentos-entrada/coleta",
        "/api/documentos-entrada",
        "/api/documentos-entrada/{documento_id}/reenviar",
        "/api/planos",
        "/api/usuarios",
        "/api/usuarios/plano",
        "/api/empresas/{empresa_id}/vincular-usuario",
        "/api/webhooks/stone/{empresa_id}",
        "/api/emissoes/manual",
        "/api/emissoes",
        "/api/emissoes/{emissao_id}/xml",
        "/api/emissoes/download-xmls",
        "/api/emissoes/download-pdfs",
        "/api/emissoes/excluir-lote",
        "/api/emissoes/{emissao_id}/emitir",
        "/api/emissoes/emitir-lote",
        "/api/emissoes/{emissao_id}/resposta-bruta",
        "/api/emissoes/{emissao_id}/requisicao-bruta",
        "/api/emissoes/{emissao_id}/pdf",
        "/api/emissoes/{emissao_id}/cancelar",
        "/api/emissoes/{emissao_id}",
        "/api/emissoes/csv/preview",
        "/api/emissoes/csv/confirmar",
        "/api/dashboard",
        "/api/dashboard/resumo",
        "/api/produtos",
        "/api/produtos/{produto_id}",
        "/api/emissoes-nfe",
        "/api/rascunhos-nfe",
        "/api/rascunhos-nfe/{rascunho_id}",
        "/api/emissoes-nfe/{emissao_id}",
        "/api/emissoes-nfe/{emissao_id}/reenviar",
        "/api/emissoes-nfe/{emissao_id}/xml",
        "/api/emissoes-nfe/{emissao_id}/pdf",
        "/api/emissoes-nfe/{emissao_id}/cancelar",
        "/api/emissoes-nfe/{emissao_id}/xml-cancelamento",
        "/api/emissoes-nfe/sefaz/status",
        "/api/municipios",
        "/api/monitor-nfse",
        "/api/monitor-nfse/status",
        "/api/monitor-nfse/atualizar",
        "/api/monitor-nfse/{nota_id}/xml",
    }
    faltando = esperadas - caminhos
    assert not faltando, f"rotas nao registradas: {faltando}"

    # /assets e /{caminho_completo:path} so existem quando frontend/dist/ ja
    # foi gerado (npm run build) — condicional em app/main.py. Tolerados
    # aqui porque a presenca depende do ambiente, nao sao rotas de API.
    toleradas_spa = {"/assets", "/{caminho_completo:path}"}

    inesperadas = {
        c for c in caminhos
        if c not in esperadas and c not in toleradas_spa
        and not c.startswith("/openapi") and not c.startswith("/docs") and not c.startswith("/redoc")
    }
    assert not inesperadas, f"rotas sem prefixo /api ou inesperadas: {inesperadas}"
