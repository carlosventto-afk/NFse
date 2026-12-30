"""API de configuracao e acompanhamento dos documentos de entrada."""
import functools
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import get_db
from app.main import app
from app.models import DestinatarioEntrada, DocumentoEntrada, PapelUsuario
from tests.apoio import criar_empresa_e_token

AGORA = datetime.now(timezone.utc)


async def _yield_session(session):
    yield session


@pytest.fixture
def api(db_session):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)

    async def pedir(metodo, caminho, token, **kwargs):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            return await c.request(
                metodo, f"/api/documentos-entrada{caminho}", headers={"Authorization": f"Bearer {token}"}, **kwargs)

    yield pedir
    app.dependency_overrides.clear()


async def _admin(db_session, email="adm@teste.com", cnpj="12345678000199", **kw):
    return await criar_empresa_e_token(db_session, papel=PapelUsuario.admin, email=email, cnpj=cnpj, **kw)


async def _confirmar(db_session, empresa, email="a@x.com"):
    db_session.add(DestinatarioEntrada(
        empresa_id=empresa.id, email=email, token_confirmacao=f"t-{email}-{empresa.id}", confirmado_em=AGORA))
    await db_session.commit()


async def _doc(db_session, empresa, n=1, **kw) -> DocumentoEntrada:
    d = DocumentoEntrada(
        empresa_id=empresa.id, tipo=kw.pop("tipo", "nfe"), chave_acesso=f"{n:044d}", nsu=n,
        situacao_xml=kw.pop("situacao_xml", "completo"), **{"xml": b"<x/>", **kw})
    db_session.add(d)
    await db_session.commit()
    return d


async def test_ativar_sem_destinatario_confirmado_422(db_session, api):
    _, token = await _admin(db_session)
    r = await api("PUT", "/config", token, json={"ativa": True, "dias_guarda": 30, "dias_pos_envio": 30})
    assert r.status_code == 422


async def test_ativar_com_confirmado_200(db_session, api):
    empresa, token = await _admin(db_session)
    await _confirmar(db_session, empresa)
    r = await api("PUT", "/config", token, json={"ativa": True, "dias_guarda": 7, "dias_pos_envio": 0})
    assert r.status_code == 200 and r.json() == {"ativa": True, "dias_guarda": 7, "dias_pos_envio": 0}
    assert (await api("GET", "/config", token)).json()["dias_guarda"] == 7


async def test_desativar_nao_exige_destinatario(db_session, api):
    _, token = await _admin(db_session)
    r = await api("PUT", "/config", token, json={"ativa": False, "dias_guarda": 30, "dias_pos_envio": 30})
    assert r.status_code == 200


@pytest.mark.parametrize("campo,valor", [("dias_guarda", -1), ("dias_guarda", 366), ("dias_pos_envio", 400)])
async def test_dias_fora_de_0_365_422(db_session, api, campo, valor):
    _, token = await _admin(db_session)
    corpo = {"ativa": False, "dias_guarda": 30, "dias_pos_envio": 30, campo: valor}
    assert (await api("PUT", "/config", token, json=corpo)).status_code == 422


async def test_resumo_conta_por_situacao(db_session, api):
    empresa, token = await _admin(db_session)
    await _doc(db_session, empresa, 1)                                            # aguardando prazo
    await _doc(db_session, empresa, 2, enviado_em=AGORA)                          # enviado
    await _doc(db_session, empresa, 3, enviado_em=AGORA, excluido_em=AGORA, xml=None)  # excluido
    await _doc(db_session, empresa, 4, envio_erro="falhou")                       # erro
    await _doc(db_session, empresa, 5, situacao_xml="sem_xml_completo", xml=None)
    r = (await api("GET", "/resumo", token)).json()
    assert r == {"coletados": 5, "aguardando_prazo": 1, "enviados": 1, "excluidos": 1, "com_erro": 1, "sem_xml_completo": 1}


async def test_listagem_filtra_por_tipo_e_nao_devolve_xml(db_session, api):
    empresa, token = await _admin(db_session)
    await _doc(db_session, empresa, 1, tipo="nfe")
    await _doc(db_session, empresa, 2, tipo="cte")
    r = (await api("GET", "?tipo=cte", token)).json()
    assert r["total"] == 1 and r["itens"][0]["tipo"] == "cte"
    assert "xml" not in r["itens"][0]


async def test_listagem_filtra_por_situacao(db_session, api):
    empresa, token = await _admin(db_session)
    await _doc(db_session, empresa, 1)
    await _doc(db_session, empresa, 2, enviado_em=AGORA)
    assert (await api("GET", "?situacao=enviado", token)).json()["total"] == 1


async def test_reenviar_excluido_409(db_session, api):
    empresa, token = await _admin(db_session)
    d = await _doc(db_session, empresa, enviado_em=AGORA, excluido_em=AGORA, xml=None)
    assert (await api("POST", f"/{d.id}/reenviar", token)).status_code == 409


async def test_reenviar_volta_o_documento_para_a_fila(db_session, api):
    empresa, token = await _admin(db_session)
    d = await _doc(db_session, empresa, enviado_em=AGORA, excluir_em=AGORA + timedelta(days=3), envio_tentativas=3)
    assert (await api("POST", f"/{d.id}/reenviar", token)).status_code == 204
    await db_session.refresh(d)
    assert (d.enviado_em, d.excluir_em, d.envio_tentativas, d.envio_erro) == (None, None, 0, None)


async def test_operador_recebe_403_em_todas(db_session, api):
    empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.operador)
    d = await _doc(db_session, empresa)
    for metodo, caminho, corpo in [
        ("GET", "/config", None), ("PUT", "/config", {"ativa": False, "dias_guarda": 1, "dias_pos_envio": 1}),
        ("GET", "/resumo", None), ("GET", "", None), ("POST", f"/{d.id}/reenviar", None),
    ]:
        r = await api(metodo, caminho, token, **({"json": corpo} if corpo else {}))
        assert r.status_code == 403, (metodo, caminho)


async def test_empresa_so_ve_os_proprios_documentos(db_session, api):
    empresa, token = await _admin(db_session)
    outra, _ = await _admin(db_session, email="outra@teste.com", cnpj="99888777000166")
    await _doc(db_session, outra, 1)
    mio = await _doc(db_session, empresa, 2)
    assert (await api("GET", "", token)).json()["total"] == 1
    assert (await api("GET", "/resumo", token)).json()["coletados"] == 1
    outro_doc = await _doc(db_session, outra, 3)
    assert (await api("POST", f"/{outro_doc.id}/reenviar", token)).status_code == 404
    assert mio.id


async def test_coleta_expoe_o_erro_de_cada_cursor(db_session, api):
    from app.models import DistribuicaoDfe
    empresa, token = await _admin(db_session)
    db_session.add(DistribuicaoDfe(
        empresa_id=empresa.id, tipo="nfe", cnpj=empresa.cnpj, ultimo_erro="656: consumo indevido"))
    await db_session.commit()
    r = (await api("GET", "/coleta", token)).json()
    assert r[0]["tipo"] == "nfe" and r[0]["ultimo_erro"] == "656: consumo indevido"


async def test_reenviar_resumo_diz_que_nao_ha_xml(db_session, api):
    empresa, token = await _admin(db_session)
    d = await _doc(db_session, empresa, situacao_xml="resumo", xml=None)
    r = await api("POST", f"/{d.id}/reenviar", token)
    assert r.status_code == 409 and "ainda não chegou" in r.json()["detail"]
