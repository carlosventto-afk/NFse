"""Cliente do MS-Importacao do NFstock (Alterdata) -- docs-nfstock.pack.alterdata.com.br.

Envio em tres passos: POST /storage (pede URL pre-assinada do S3), PUT do
arquivo nessa URL (expira em 1 minuto, sem Authorization) e GET
/storage/arquivo/{id} para saber se o processamento deles aceitou o XML."""
from __future__ import annotations

import httpx

BASE_URL_PADRAO = "https://ms-importacao-service-nfstock.alterdatasoftware.com.br"
TAMANHO_MAXIMO_BYTES = 30_000_000


class NfstockError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class NfstockClient:
    def __init__(self, token: str, base_url: str = BASE_URL_PADRAO, transport: httpx.AsyncBaseTransport | None = None):
        self._token = token
        self._transport = transport
        self._client = httpx.AsyncClient(base_url=base_url, timeout=30.0, transport=transport)

    async def close(self) -> None:
        await self._client.aclose()

    @property
    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def _enviar(self, requisicao: str, **kwargs) -> httpx.Response:
        try:
            resposta = await self._client.request(**kwargs)
        except httpx.HTTPError as exc:
            raise NfstockError(f"{requisicao}: falha de rede ({exc.__class__.__name__})") from exc
        if resposta.status_code >= 400:
            raise NfstockError(
                f"{requisicao}: HTTP {resposta.status_code}", status_code=resposta.status_code, body=resposta.text[:500],
            )
        return resposta

    async def enviar_xml(self, xml: bytes) -> str:
        """Sobe o XML e devolve o id do arquivo para consultar o processamento."""
        if len(xml) > TAMANHO_MAXIMO_BYTES:
            raise NfstockError("XML maior que o limite de 30 MB do NFstock")
        pedido = await self._enviar(
            "pedir URL de upload", method="POST", url="/storage",
            json={"size": len(xml), "extension": ".xml"}, headers=self._auth,
        )
        dados = pedido.json()
        url, arquivo_id = dados.get("url"), dados.get("id")
        if not url or not arquivo_id:
            raise NfstockError("pedir URL de upload: resposta sem url/id", body=pedido.text[:500])
        # A URL ja leva a assinatura: sem Authorization e sem headers extras.
        try:
            async with httpx.AsyncClient(timeout=60.0, transport=self._transport) as s3:
                resposta = await s3.put(url, content=xml)
        except httpx.HTTPError as exc:
            raise NfstockError(f"upload: falha de rede ({exc.__class__.__name__})") from exc
        if resposta.status_code >= 400:
            raise NfstockError(
                f"upload: HTTP {resposta.status_code}", status_code=resposta.status_code, body=resposta.text[:500],
            )
        return str(arquivo_id)

    async def consultar(self, arquivo_id: str) -> dict:
        resposta = await self._enviar(
            "consultar arquivo", method="GET", url=f"/storage/arquivo/{arquivo_id}", headers=self._auth,
        )
        return resposta.json()
