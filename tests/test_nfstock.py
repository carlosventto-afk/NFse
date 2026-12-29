import functools
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.adapters.nfstock_client import NfstockClient, NfstockError
from app.config import get_settings
from app.crypto import cifrar
from app.db import get_db
from app.main import app
from app.models import Emissao, EmissaoNfe, OrigemEmissao, PapelUsuario, StatusEmissao
from app.nfstock import CANCELAMENTO_NFE, CANCELAMENTO_NFSE, MAX_TENTATIVAS, NOTA_NFE, NOTA_NFSE, processar_um_envio_nfstock, processar_uma_confirmacao_nfstock
from app.security import criar_token
from tests.apoio import criar_empresa_titular

URL_S3 = "https://s3.exemplo/arquivo-1?Signature=x"


def _transporte(estado: dict, *, status_consulta: dict | None = None, falha_storage: int | None = None):
    def tratar(req: httpx.Request) -> httpx.Response:
        estado.setdefault("chamadas", []).append((req.method, str(req.url), dict(req.headers)))
        if req.method == "POST" and req.url.path == "/storage":
            if falha_storage:
                return httpx.Response(falha_storage, text="erro")
            estado["corpo"] = json.loads(req.content)
            return httpx.Response(200, json={"mensagem": "ok", "url": URL_S3, "id": "arq-1"})
        if req.method == "PUT":
            estado["xml"] = req.content
            return httpx.Response(200)
        if req.method == "GET":
            return httpx.Response(200, json=status_consulta or {"status": "Uploaded", "log": ""})
        return httpx.Response(404)
    return httpx.MockTransport(tratar)


async def _empresa_ligada(db_session, **extra):
    empresa, _ = await criar_empresa_titular(
        db_session,
        nfstock_token_cifrado=cifrar("token-do-nfstock", get_settings().fernet_key),
        nfstock_ativo_desde=datetime.now(timezone.utc) - timedelta(hours=1),
        **extra,
    )
    return empresa


def _nfe(empresa, **kw):
    dados = dict(
        empresa_id=empresa.id, modelo=55, serie="1", numero=1, status=StatusEmissao.autorizada,
        chave_acesso="1" * 44, xml_nfe=b"<nfeProc/>",
    )
    dados.update(kw)
    return EmissaoNfe(**dados)


@pytest.mark.asyncio
async def test_cliente_envia_xml_em_tres_passos_sem_authorization_no_s3():
    estado = {}
    cliente = NfstockClient("tok", transport=_transporte(estado))
    assert await cliente.enviar_xml(b"<a/>") == "arq-1"
    assert estado["corpo"] == {"size": 4, "extension": ".xml"}
    assert estado["xml"] == b"<a/>"
    post, put = estado["chamadas"]
    assert post[2]["authorization"] == "Bearer tok"
    assert "authorization" not in put[2]
    await cliente.close()


@pytest.mark.asyncio
async def test_cliente_erro_http_vira_nfstock_error():
    cliente = NfstockClient("tok", transport=_transporte({}, falha_storage=401))
    with pytest.raises(NfstockError) as exc:
        await cliente.enviar_xml(b"<a/>")
    assert exc.value.status_code == 401
    await cliente.close()


@pytest.mark.asyncio
async def test_envia_nfe_autorizada_e_depois_confirma(db_session):
    empresa = await _empresa_ligada(db_session)
    nota = _nfe(empresa)
    db_session.add(nota)
    await db_session.commit()
    estado = {}

    assert await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte(estado))
    await db_session.refresh(nota)
    assert (nota.nfstock_status, nota.nfstock_arquivo_id) == ("enviado", "arq-1")
    assert estado["xml"] == b"<nfeProc/>"

    # Ainda dentro do intervalo de consulta: nada a confirmar.
    assert not await processar_uma_confirmacao_nfstock(db_session, NOTA_NFE, transport=_transporte(estado))
    nota.nfstock_proxima_tentativa_em = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db_session.commit()
    assert await processar_uma_confirmacao_nfstock(db_session, NOTA_NFE, transport=_transporte(estado))
    await db_session.refresh(nota)
    assert nota.nfstock_status == "confirmado"
    assert not await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte(estado))


@pytest.mark.asyncio
async def test_envia_nfse_pelo_xml_nfse(db_session):
    empresa = await _empresa_ligada(db_session)
    nota = Emissao(
        empresa_id=empresa.id, origem=OrigemEmissao.manual, status=StatusEmissao.autorizada,
        descricao="x", valor=Decimal("10"), competencia=datetime.now().date(), xml_nfse=b"<NFSe/>",
    )
    db_session.add(nota)
    await db_session.commit()
    estado = {}
    assert await processar_um_envio_nfstock(db_session, NOTA_NFSE, transport=_transporte(estado))
    assert estado["xml"] == b"<NFSe/>"


@pytest.mark.asyncio
async def test_nfstock_recusa_o_xml_marca_erro_sem_repetir(db_session):
    empresa = await _empresa_ligada(db_session)
    nota = _nfe(empresa, nfstock_status="enviado", nfstock_arquivo_id="arq-1")
    db_session.add(nota)
    await db_session.commit()
    resposta = {"status": "Com Erro", "log": "Erro de Schema"}
    assert await processar_uma_confirmacao_nfstock(
        db_session, NOTA_NFE, transport=_transporte({}, status_consulta=resposta))
    await db_session.refresh(nota)
    assert (nota.nfstock_status, nota.nfstock_erro) == ("erro", "Erro de Schema")


@pytest.mark.asyncio
async def test_falha_de_rede_agenda_retentativa_e_desiste_no_limite(db_session):
    empresa = await _empresa_ligada(db_session)
    nota = _nfe(empresa)
    db_session.add(nota)
    await db_session.commit()
    assert await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte({}, falha_storage=500))
    await db_session.refresh(nota)
    assert nota.nfstock_status is None and nota.nfstock_tentativas == 1
    assert nota.nfstock_proxima_tentativa_em > datetime.now(timezone.utc)
    # Backoff vigente: nao tenta de novo ainda.
    assert not await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte({}))

    nota.nfstock_tentativas = MAX_TENTATIVAS - 1
    nota.nfstock_proxima_tentativa_em = None
    await db_session.commit()
    await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte({}, falha_storage=500))
    await db_session.refresh(nota)
    assert nota.nfstock_status == "erro"


@pytest.mark.asyncio
async def test_ignora_nota_antiga_nao_autorizada_e_empresa_sem_token(db_session):
    empresa = await _empresa_ligada(db_session)
    antiga = _nfe(empresa, numero=1, criado_em=empresa.nfstock_ativo_desde - timedelta(days=1))
    rejeitada = _nfe(empresa, numero=2, status=StatusEmissao.rejeitada)
    db_session.add_all([antiga, rejeitada])
    outra, _ = await criar_empresa_titular(db_session, cnpj="99999999000191", email_titular="o@t.com")
    db_session.add(_nfe(outra, numero=3))
    await db_session.commit()
    assert not await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte({}))


@pytest.mark.asyncio
async def test_cancelamento_so_vai_depois_da_nota_confirmada(db_session):
    empresa = await _empresa_ligada(db_session)
    nota = _nfe(empresa, status=StatusEmissao.cancelada, xml_cancelamento=b"<procEventoNFe/>")
    db_session.add(nota)
    await db_session.commit()
    estado = {}
    # A nota em si nunca chegou la: o evento espera.
    assert not await processar_um_envio_nfstock(db_session, CANCELAMENTO_NFE, transport=_transporte(estado))
    nota.nfstock_status = "confirmado"
    await db_session.commit()
    assert await processar_um_envio_nfstock(db_session, CANCELAMENTO_NFE, transport=_transporte(estado))
    await db_session.refresh(nota)
    assert estado["xml"] == b"<procEventoNFe/>"
    assert (nota.nfstock_cancel_status, nota.nfstock_cancel_arquivo_id) == ("enviado", "arq-1")
    nota.nfstock_cancel_proxima_tentativa_em = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db_session.commit()
    assert await processar_uma_confirmacao_nfstock(db_session, CANCELAMENTO_NFE, transport=_transporte(estado))
    await db_session.refresh(nota)
    assert nota.nfstock_cancel_status == "confirmado"
    # A nota original nao e reenviada por estar cancelada.
    assert not await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte(estado))


@pytest.mark.asyncio
async def test_cancelamento_da_nfse_envia_o_xml_do_evento(db_session):
    empresa = await _empresa_ligada(db_session)
    nota = Emissao(
        empresa_id=empresa.id, origem=OrigemEmissao.manual, status=StatusEmissao.cancelada,
        descricao="x", valor=Decimal("10"), competencia=datetime.now().date(), xml_nfse=b"<NFSe/>",
        xml_cancelamento=b"<evento/>", nfstock_status="confirmado",
    )
    db_session.add(nota)
    await db_session.commit()
    estado = {}
    assert await processar_um_envio_nfstock(db_session, CANCELAMENTO_NFSE, transport=_transporte(estado))
    assert estado["xml"] == b"<evento/>"
    await db_session.refresh(nota)
    assert nota.nfstock_cancel_status == "enviado"


@pytest.mark.asyncio
async def test_historico_cancelada_vai_a_nota_e_depois_o_cancelamento(db_session):
    empresa = await _empresa_ligada(db_session)
    antiga = _nfe(
        empresa, status=StatusEmissao.cancelada, xml_cancelamento=b"<ev/>",
        criado_em=empresa.nfstock_ativo_desde - timedelta(days=30),
    )
    sem_evento = _nfe(
        empresa, numero=2, status=StatusEmissao.cancelada, criado_em=empresa.nfstock_ativo_desde - timedelta(days=30),
    )
    db_session.add_all([antiga, sem_evento])
    await db_session.commit()
    estado = {}
    assert not await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte(estado))  # antes do inicio

    empresa.nfstock_ativo_desde = empresa.nfstock_ativo_desde - timedelta(days=60)
    await db_session.commit()
    assert await processar_um_envio_nfstock(db_session, NOTA_NFE, transport=_transporte(estado))
    await db_session.refresh(antiga)
    assert antiga.nfstock_status == "enviado"
    await db_session.refresh(sem_evento)
    assert sem_evento.nfstock_status is None  # cancelada sem o XML do evento: nao ha o que mandar


@pytest.mark.asyncio
async def test_endpoint_historico_recua_a_data_de_inicio(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    token = criar_token(titular, empresa_id=empresa.id, papel=PapelUsuario.admin)
    cab = {"Authorization": f"Bearer {token}"}
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/api/empresas/nfstock/historico", json={}, headers=cab)
            assert r.status_code == 422  # sem token ainda
            await c.put("/api/empresas/nfstock", json={"token": "token-longo-123"}, headers=cab)
            db_session.add(_nfe(empresa, criado_em=datetime(2026, 3, 10, tzinfo=timezone.utc)))
            await db_session.commit()
            r = await c.post("/api/empresas/nfstock/historico", json={"desde": "2026-01-01"}, headers=cab)
            assert r.status_code == 200
            assert r.json()["ativo_desde"].startswith("2026-01-01") and r.json()["pendentes"] == 1
            # Data posterior nao avanca o inicio.
            r = await c.post("/api/empresas/nfstock/historico", json={"desde": "2026-06-01"}, headers=cab)
            assert r.json()["ativo_desde"].startswith("2026-01-01")
            r = await c.post("/api/empresas/nfstock/historico", json={}, headers=cab)
            assert r.json()["ativo_desde"].startswith("2000-01-01")
    finally:
        app.dependency_overrides.clear()


async def _yield_session(session):
    yield session


@pytest.mark.asyncio
async def test_endpoints_configurar_consultar_reenviar_e_desligar(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    token = criar_token(titular, empresa_id=empresa.id, papel=PapelUsuario.admin)
    cab = {"Authorization": f"Bearer {token}"}
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            assert (await c.get("/api/empresas/nfstock", headers=cab)).json()["configurado"] is False
            r = await c.put("/api/empresas/nfstock", json={"token": "token-longo-123"}, headers=cab)
            assert r.status_code == 200 and r.json()["configurado"] is True
            assert "token" not in r.text
            db_session.add(_nfe(empresa, nfstock_status="erro", nfstock_erro="x"))
            await db_session.commit()
            r = await c.get("/api/empresas/nfstock", headers=cab)
            assert r.json()["com_erro"] == 1
            r = await c.post("/api/empresas/nfstock/reenviar", headers=cab)
            assert (r.json()["pendentes"], r.json()["com_erro"]) == (1, 0)
            r = await c.delete("/api/empresas/nfstock", headers=cab)
            assert r.json()["configurado"] is False
    finally:
        app.dependency_overrides.clear()
