"""Worker: envio do evento de cancelamento da NF-e (110111) a SEFAZ."""
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from cryptography.fernet import Fernet
from lxml import etree

from app.config import get_settings
from app.models import AmbienteEnum, StatusEmissao
from app.worker import processar_um_cancelamento_pendente_nfe
from nfe_core import NFE_NS, RespostaConsulta, RespostaEvento
from nfse_core.signer import DS_NS
from tests.test_worker_nfe import _criar_emissao_nfe_pendente

_CHAVE = "15261212345678000199550010000000011000000014"


async def _pedido_de_cancelamento(db_session, **kwargs):
    emissao = await _criar_emissao_nfe_pendente(
        db_session, status=StatusEmissao.cancelamento_pendente, chave_acesso=_CHAVE,
        protocolo_autorizacao="115260000000001", xml_nfe=b"<nfeProc/>", **kwargs,
    )
    emissao.justificativa_cancelamento = "Venda desfeita a pedido do cliente"
    emissao.autorizada_em = datetime.now(timezone.utc)
    await db_session.commit()
    return emissao


def _ret_evento(c_stat: str) -> bytes:
    return (
        f'<retEvento xmlns="{NFE_NS}" versao="1.00"><infEvento><cStat>{c_stat}</cStat>'
        "<nProt>115260000000099</nProt></infEvento></retEvento>"
    ).encode()


@patch("app.worker.SefazClient")
async def test_cancelamento_homologado_guarda_protocolo_e_comprovante(mock_client_cls, db_session):
    mock_client_cls.return_value.registrar_evento = AsyncMock(return_value=RespostaEvento(
        registrado=True, c_stat="135", x_motivo="Evento registrado e vinculado a NF-e",
        protocolo="115260000000099", ret_evento=_ret_evento("135"),
    ))
    emissao = await _pedido_de_cancelamento(db_session)

    assert await processar_um_cancelamento_pendente_nfe(db_session, get_settings()) is True

    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.cancelada
    assert emissao.protocolo_cancelamento == "115260000000099"
    assert emissao.cancelada_em is not None
    proc = etree.fromstring(emissao.xml_cancelamento)
    assert proc.tag == f"{{{NFE_NS}}}procEventoNFe"
    assert proc.find(f"{{{NFE_NS}}}evento/{{{DS_NS}}}Signature") is not None
    assert proc.find(f"{{{NFE_NS}}}retEvento") is not None

    lote, uf, ambiente = mock_client_cls.return_value.registrar_evento.call_args.args
    inf = etree.fromstring(lote).find(f".//{{{NFE_NS}}}infEvento")
    assert inf.findtext(f"{{{NFE_NS}}}chNFe") == _CHAVE
    assert inf.findtext(f"{{{NFE_NS}}}tpAmb") == "2"
    assert inf.findtext(f".//{{{NFE_NS}}}xJust") == "Venda desfeita a pedido do cliente"
    assert (uf, ambiente.value) == ("PA", "homologacao")


@patch("app.worker.SefazClient")
async def test_evento_vai_no_ambiente_da_nota_e_nao_no_atual_da_empresa(mock_client_cls, db_session):
    mock_client_cls.return_value.registrar_evento = AsyncMock(return_value=RespostaEvento(
        registrado=True, c_stat="135", x_motivo="ok", protocolo="1", ret_evento=_ret_evento("135"),
    ))
    await _pedido_de_cancelamento(
        db_session, empresa_ambiente=AmbienteEnum.homologacao, ambiente=AmbienteEnum.producao,
    )

    await processar_um_cancelamento_pendente_nfe(db_session, get_settings())

    lote, _uf, ambiente = mock_client_cls.return_value.registrar_evento.call_args.args
    assert ambiente.value == "producao"
    assert etree.fromstring(lote).findtext(f".//{{{NFE_NS}}}tpAmb") == "1"


@patch("app.worker.SefazClient")
async def test_cancelamento_recusado_vira_erro_com_o_motivo_da_sefaz(mock_client_cls, db_session):
    mock_client_cls.return_value.registrar_evento = AsyncMock(return_value=RespostaEvento(
        registrado=False, c_stat="501", x_motivo="Rejeicao: Prazo de cancelamento superior ao previsto na Legislacao",
    ))
    emissao = await _pedido_de_cancelamento(db_session)

    await processar_um_cancelamento_pendente_nfe(db_session, get_settings())

    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.erro_cancelamento
    assert json.loads(emissao.erros)[0] == {
        "codigo": "501", "titulo": "Rejeicao: Prazo de cancelamento superior ao previsto na Legislacao",
    }
    assert emissao.protocolo_cancelamento is None


@patch("app.worker.SefazClient")
async def test_duplicidade_de_evento_confirma_pela_consulta(mock_client_cls, db_session):
    mock_client_cls.return_value.registrar_evento = AsyncMock(return_value=RespostaEvento(
        registrado=False, c_stat="573", x_motivo="Rejeicao: Duplicidade de evento",
    ))
    mock_client_cls.return_value.consultar_protocolo = AsyncMock(return_value=RespostaConsulta(
        autorizada=True, c_stat="100", x_motivo="x", cancelada=True,
    ))
    emissao = await _pedido_de_cancelamento(db_session)

    await processar_um_cancelamento_pendente_nfe(db_session, get_settings())

    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.cancelada


@patch("app.worker.SefazClient")
async def test_falha_de_transporte_vira_erro_e_nao_repete_sozinho(mock_client_cls, db_session):
    mock_client_cls.return_value.registrar_evento = AsyncMock(side_effect=OSError("timeout"))
    emissao = await _pedido_de_cancelamento(db_session)

    await processar_um_cancelamento_pendente_nfe(db_session, get_settings())

    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.erro_cancelamento
    assert "confira a nota" in json.loads(emissao.erros)[0]["titulo"]
    # nada mais na fila: o worker nao fica martelando a SEFAZ
    assert await processar_um_cancelamento_pendente_nfe(db_session, get_settings()) is False


@patch("app.worker.SefazClient")
async def test_certificado_ilegivel_nao_envia(mock_client_cls, db_session):
    mock_client_cls.return_value.registrar_evento = AsyncMock()
    emissao = await _pedido_de_cancelamento(db_session, fernet_key=Fernet.generate_key().decode())

    await processar_um_cancelamento_pendente_nfe(db_session, get_settings())

    mock_client_cls.return_value.registrar_evento.assert_not_called()
    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.erro_cancelamento


async def test_sem_pedido_pendente_nao_faz_nada(db_session):
    assert await processar_um_cancelamento_pendente_nfe(db_session, get_settings()) is False
