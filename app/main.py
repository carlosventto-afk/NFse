from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.routers import (
    auth, clientes, convites, dashboard, documentos_entrada, emissoes, emissoes_nfe, empresas, formas_pagamento, modelos_descricao, monitor_nfse, municipios,
    pedidos_servico,
    planos, produtos, rascunhos_nfe, usuarios, webhook_stone,
)

app = FastAPI(title="NFS-e Automatizada")
app.include_router(auth.router, prefix="/api")
app.include_router(convites.router, prefix="/api")
app.include_router(clientes.router, prefix="/api")
app.include_router(produtos.router, prefix="/api")
app.include_router(formas_pagamento.router, prefix="/api")
app.include_router(empresas.router, prefix="/api")
app.include_router(emissoes.router, prefix="/api")
app.include_router(pedidos_servico.router, prefix="/api")
app.include_router(modelos_descricao.router, prefix="/api")
app.include_router(emissoes_nfe.router, prefix="/api")
app.include_router(rascunhos_nfe.router, prefix="/api")
app.include_router(monitor_nfse.router, prefix="/api")
app.include_router(documentos_entrada.router, prefix="/api")
app.include_router(planos.router, prefix="/api")
app.include_router(usuarios.router, prefix="/api")
app.include_router(webhook_stone.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(municipios.router, prefix="/api")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def arquivo_do_frontend(dist: Path, caminho: str) -> Path:
    """Arquivo da raiz do build (favicon.svg etc.) quando existe; qualquer
    outro caminho e rota do react-router e recebe o index.html. Nunca serve
    nada fora do build."""
    if caminho:
        candidato = (dist / caminho).resolve()
        if candidato.is_relative_to(dist.resolve()) and candidato.is_file():
            return candidato
    return dist / "index.html"

if _FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=_FRONTEND_DIST / "assets"), name="frontend-assets")

    @app.get("/{caminho_completo:path}")
    async def servir_spa(caminho_completo: str) -> FileResponse:
        # Qualquer rota que nao seja /api, /health ou /assets cai aqui e
        # devolve o index.html — o roteamento de verdade (login, emissoes,
        # etc.) e feito pelo react-router no navegador, nao pelo backend.
        return FileResponse(arquivo_do_frontend(_FRONTEND_DIST, caminho_completo))
