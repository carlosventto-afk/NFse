"""Cliente da distribuicao de documentos do ADN (Ambiente de Dados Nacional).

GET /contribuintes/DFe/{NSU}: NFS-e e eventos em que o CNPJ aparece como
prestador, tomador ou intermediario. Autenticacao por mTLS com o A1.
Contrato confirmado em producao restrita em 18/12/2026.
"""
from __future__ import annotations

import os
import ssl
import tempfile

import httpx

from nfse_core.client import SefinError
from nfse_core.signer import load_pfx_pem

ADN_BASE_URLS = {
    "homologacao": "https://adn.producaorestrita.nfse.gov.br/contribuintes",
    "producao": "https://adn.nfse.gov.br/contribuintes",
}


class AdnRejeicao(SefinError):
    """O ADN respondeu e recusou a consulta (certificado, procuracao...)."""

    def __init__(self, codigo: str, descricao: str):
        super().__init__(f"[{codigo}] {descricao}" if codigo else descricao)
        self.codigo = codigo


def ler_distribuicao(http_status: int, corpo: dict) -> list[dict]:
    """Itens do lote; lista vazia SO quando o ADN diz que nao ha documento.

    Um 404 sem o corpo do ADN (rota mudou, gateway) e falha: trata-lo como
    "nada novo" faria o monitor parar calado."""
    status = corpo.get("StatusProcessamento")
    itens = corpo.get("LoteDFe") or []
    if http_status == 200 and status == "DOCUMENTOS_LOCALIZADOS":
        return itens
    if status == "NENHUM_DOCUMENTO_LOCALIZADO":
        return []
    if status == "REJEICAO":
        erro = next(iter(corpo.get("Erros") or []), {})
        raise AdnRejeicao(erro.get("Codigo") or "", erro.get("Descricao") or "consulta recusada sem motivo informado")
    raise SefinError(f"resposta inesperada do ADN (HTTP {http_status})", status_code=http_status)


def _contexto_mtls(pfx_base64: str, senha: str | None) -> ssl.SSLContext:
    chave, cert, cadeia = load_pfx_pem(pfx_base64, senha)
    contexto = ssl.create_default_context()
    caminhos: list[str] = []
    try:
        # load_cert_chain so aceita arquivo; apagados assim que carregados.
        for conteudo in (cert + b"".join(cadeia), chave):
            with tempfile.NamedTemporaryFile(suffix=".pem", delete=False) as arquivo:
                caminhos.append(arquivo.name)
                arquivo.write(conteudo)
        contexto.load_cert_chain(*caminhos)
    finally:
        for caminho in caminhos:
            os.unlink(caminho)
    return contexto


class AdnClient:
    def __init__(
        self, ambiente: str, pfx_base64: str = "", senha: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        opcoes = {"transport": transport} if transport else {"verify": _contexto_mtls(pfx_base64, senha)}
        self._client = httpx.AsyncClient(base_url=ADN_BASE_URLS[ambiente], timeout=60.0, **opcoes)

    async def close(self) -> None:
        await self._client.aclose()

    async def distribuir(self, nsu: int, cnpj: str) -> list[dict]:
        """Documentos com NSU MAIOR que `nsu` (0 = desde o inicio).

        `cnpjConsulta` vai sempre: sem ele o ADN rejeitou a consulta do
        certificado de teste sem informar motivo."""
        try:
            resposta = await self._client.get(f"/DFe/{nsu}", params={"cnpjConsulta": cnpj, "lote": "true"})
        except httpx.HTTPError as exc:
            raise SefinError(f"falha de rede com o ADN ({type(exc).__name__}): {exc}") from exc
        try:
            corpo = resposta.json()
        except ValueError:
            corpo = {}
        return ler_distribuicao(resposta.status_code, corpo if isinstance(corpo, dict) else {})
