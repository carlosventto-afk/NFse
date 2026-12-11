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
