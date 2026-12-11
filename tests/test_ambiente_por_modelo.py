"""Ambiente (homologacao/producao) proprio para NF-e e NFC-e."""
from unittest.mock import AsyncMock, patch

from lxml import etree

from app.config import get_settings
from app.models import AmbienteEnum, Empresa
from app.worker import processar_uma_pendente_nfe
from nfe_core import NFE_NS
from tests.test_worker_nfce import _virar_nfce
from tests.test_worker_nfe import _criar_emissao_nfe_pendente, _resposta_autorizada


def test_ambiente_do_modelo_escolhe_a_coluna_certa():
    empresa = Empresa(
        ambiente=AmbienteEnum.homologacao,
        ambiente_nfe=AmbienteEnum.producao,
        ambiente_nfce=AmbienteEnum.homologacao,
    )
    assert empresa.ambiente_do_modelo(55) == AmbienteEnum.producao
    assert empresa.ambiente_do_modelo(65) == AmbienteEnum.homologacao


async def _ambientes(db_session, emissao, nfe: str, nfce: str, nfse: str):
    empresa = await db_session.get(Empresa, emissao.empresa_id)
    empresa.ambiente_nfe, empresa.ambiente_nfce = nfe, nfce
    # O ambiente da NFS-e (oposto ao esperado em cada teste) nao interfere.
    empresa.ambiente = nfse
    await db_session.commit()


def _tp_amb(mock_client_cls) -> str:
    raiz = etree.fromstring(mock_client_cls.return_value.autorizar.call_args.args[0])
    return raiz.findtext(f".//{{{NFE_NS}}}ide/{{{NFE_NS}}}tpAmb")


@patch("app.worker.SefazClient")
async def test_nfce_nova_usa_o_ambiente_da_nfce(mock_client_cls, db_session):
    mock_client_cls.return_value.autorizar = AsyncMock(return_value=_resposta_autorizada("316260000000001"))
    emissao = await _virar_nfce(db_session, await _criar_emissao_nfe_pendente(db_session))
    await _ambientes(db_session, emissao, nfe="producao", nfce="homologacao", nfse="producao")

    assert await processar_uma_pendente_nfe(db_session, get_settings()) is True

    await db_session.refresh(emissao)
    assert emissao.ambiente == "homologacao"
    assert _tp_amb(mock_client_cls) == "2"


@patch("app.worker.SefazClient")
async def test_nfe_nova_usa_o_ambiente_da_nfe(mock_client_cls, db_session):
    mock_client_cls.return_value.autorizar = AsyncMock(return_value=_resposta_autorizada("316260000000001"))
    emissao = await _criar_emissao_nfe_pendente(db_session)
    await _ambientes(db_session, emissao, nfe="producao", nfce="homologacao", nfse="homologacao")

    assert await processar_uma_pendente_nfe(db_session, get_settings()) is True

    await db_session.refresh(emissao)
    assert emissao.ambiente == "producao"
    assert _tp_amb(mock_client_cls) == "1"


# --- API: PUT /empresas/mim, GET /mim e /ativa, teste de conexao --------------

import pytest  # noqa: E402

from app.models import PapelUsuario  # noqa: E402
from tests.apoio import criar_empresa_e_token  # noqa: E402
from tests.test_emissoes_nfe_endpoint import _requisitar  # noqa: E402
from tests.test_empresas_editar import _form_edicao  # noqa: E402


async def _put(db_session, token, **campos):
    return await _requisitar(db_session, "PUT", "/api/empresas/mim", token, data=_form_edicao(**campos))


@pytest.mark.asyncio
async def test_put_grava_ambientes_por_modelo(db_session):
    empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)

    resposta = await _put(db_session, token, ambiente_nfe="producao", ambiente_nfce="homologacao")

    assert resposta.status_code == 200, resposta.text
    await db_session.refresh(empresa)
    assert (empresa.ambiente, empresa.ambiente_nfe, empresa.ambiente_nfce) == (
        "homologacao", "producao", "homologacao",
    )
    detalhe = (await _requisitar(db_session, "GET", "/api/empresas/mim", token)).json()
    assert (detalhe["ambiente_nfe"], detalhe["ambiente_nfce"]) == ("producao", "homologacao")
    ativa = (await _requisitar(db_session, "GET", "/api/empresas/ativa", token)).json()
    assert (ativa["ambiente"], ativa["ambiente_nfe"], ativa["ambiente_nfce"]) == (
        "homologacao", "producao", "homologacao",
    )
    assert ativa["emite_nfse"] is True


@pytest.mark.asyncio
async def test_put_sem_os_campos_mantem_os_atuais(db_session):
    empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)
    empresa.ambiente_nfe = "producao"
    empresa.ambiente_nfce = "producao"
    await db_session.commit()

    resposta = await _put(db_session, token, ambiente="homologacao")

    assert resposta.status_code == 200, resposta.text
    await db_session.refresh(empresa)
    assert (empresa.ambiente_nfe, empresa.ambiente_nfce) == ("producao", "producao")


@pytest.mark.asyncio
async def test_put_com_ambiente_de_modelo_invalido_da_422(db_session):
    _empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)
    assert (await _put(db_session, token, ambiente_nfce="teste")).status_code == 422
    assert (await _put(db_session, token, ambiente_nfe="x")).status_code == 422


@pytest.mark.asyncio
async def test_status_da_nfce_usa_servidor_e_ambiente_da_nfce(db_session, monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    from nfe_core import RespostaStatus

    empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)
    empresa.uf = "AP"
    empresa.ambiente_nfe = "homologacao"
    empresa.ambiente_nfce = "producao"
    await db_session.commit()
    cliente_falso = MagicMock()
    cliente_falso.status_servico = AsyncMock(return_value=RespostaStatus(
        em_operacao=True, c_stat="107", x_motivo="Servico em Operacao",
    ))
    monkeypatch.setattr("app.routers.emissoes_nfe.SefazClient", lambda *a, **k: cliente_falso)
    monkeypatch.setattr("app.routers.emissoes_nfe.decifrar", lambda valor, chave: "pfx")

    resposta = await _requisitar(db_session, "GET", "/api/emissoes-nfe/sefaz/status?modelo=65", token)

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["ambiente"] == "producao"
    chamada = cliente_falso.status_servico.call_args
    assert chamada.args[1].value == "producao"
    assert chamada.kwargs["modelo"] == 65

    padrao = await _requisitar(db_session, "GET", "/api/emissoes-nfe/sefaz/status", token)
    assert padrao.json()["ambiente"] == "homologacao"
    assert cliente_falso.status_servico.call_args.kwargs.get("modelo", 55) == 55


@pytest.mark.asyncio
async def test_status_da_nfce_em_uf_sem_nfce_devolve_mensagem(db_session):
    empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)
    empresa.uf = "MG"
    await db_session.commit()

    resposta = await _requisitar(db_session, "GET", "/api/emissoes-nfe/sefaz/status?modelo=65", token)

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["em_operacao"] is False
    assert "NFC-e" in resposta.json()["mensagem"]


@pytest.mark.asyncio
async def test_status_com_modelo_invalido_da_422(db_session):
    empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)
    empresa.uf = "AP"
    await db_session.commit()
    resposta = await _requisitar(db_session, "GET", "/api/emissoes-nfe/sefaz/status?modelo=1", token)
    assert resposta.status_code == 422


@patch("app.worker.SefazClient")
async def test_nfce_ja_montada_mantem_o_ambiente_gravado_apos_trocar_o_da_nfce(mock_client_cls, db_session):
    from app import worker
    from tests.test_worker_nfe import _consulta

    mock_client_cls.return_value.consultar_protocolo = AsyncMock(return_value=_consulta(False, "217"))
    mock_client_cls.return_value.autorizar = AsyncMock(return_value=_resposta_autorizada("316260000000002"))
    emissao = await _virar_nfce(db_session, await _criar_emissao_nfe_pendente(db_session))
    empresa = await db_session.get(Empresa, emissao.empresa_id)
    empresa.ambiente_nfce = "homologacao"
    await db_session.commit()
    chave, xml = await worker._montar_e_assinar_nfe(
        db_session, emissao, empresa, AmbienteEnum.homologacao, get_settings(),
    )
    emissao.chave_acesso, emissao.xml_nfe, emissao.ambiente = chave, xml, AmbienteEnum.homologacao
    empresa.ambiente_nfce = "producao"
    await db_session.commit()

    assert await processar_uma_pendente_nfe(db_session, get_settings()) is True

    assert mock_client_cls.return_value.consultar_protocolo.call_args.args[2].value == "homologacao"
    xml_enviado, _uf, amb_envio = mock_client_cls.return_value.autorizar.call_args.args
    assert amb_envio.value == "homologacao"
    assert _tp_amb(mock_client_cls) == "2"
