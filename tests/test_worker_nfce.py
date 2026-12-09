"""Worker: NFC-e (modelo 65) vai para o servidor da NFC-e, com QR Code e CSC."""
from unittest.mock import AsyncMock, patch

from lxml import etree

from app.config import get_settings
from app.crypto import cifrar
from app.models import Empresa, StatusEmissao
from app.worker import processar_um_cancelamento_pendente_nfe, processar_uma_pendente_nfe
from nfe_core import NFE_NS, RespostaEvento
from tests.test_worker_nfe import _criar_emissao_nfe_pendente, _resposta_autorizada
from tests.test_worker_nfe_cancelamento import _pedido_de_cancelamento, _ret_evento

_CSC = "0123456789ABCDEF0123456789ABCDEF"


async def _virar_nfce(db_session, emissao, com_csc=True):
    emissao.modelo = 65
    emissao.cliente_id = None
    emissao.indicador_presenca = 1
    empresa = await db_session.get(Empresa, emissao.empresa_id)
    # NFC-e configurada para o Amapá (Macapá)
    empresa.uf, empresa.municipio_ibge = "AP", "1600303"
    if com_csc:
        empresa.nfce_id_csc = "000001"
        empresa.nfce_csc_cifrado = cifrar(_CSC, get_settings().fernet_key)
    await db_session.commit()
    return emissao


@patch("app.worker.SefazClient")
async def test_nfce_sem_cliente_e_autorizada_no_servidor_da_nfce(mock_client_cls, db_session):
    mock_client_cls.return_value.autorizar = AsyncMock(return_value=_resposta_autorizada("316260000000001"))
    emissao = await _virar_nfce(db_session, await _criar_emissao_nfe_pendente(db_session))

    assert await processar_uma_pendente_nfe(db_session, get_settings()) is True

    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.autorizada, emissao.erros
    chamada = mock_client_cls.return_value.autorizar.call_args
    assert chamada.kwargs["modelo"] == 65
    raiz = etree.fromstring(chamada.args[0])
    assert raiz.findtext(f".//{{{NFE_NS}}}ide/{{{NFE_NS}}}mod") == "65"
    assert raiz.find(f".//{{{NFE_NS}}}dest") is None
    assert "?p=" in raiz.findtext(f"{{{NFE_NS}}}infNFeSupl/{{{NFE_NS}}}qrCode")
    assert emissao.chave_acesso[20:22] == "65"


@patch("app.worker.SefazClient")
async def test_nfce_sem_csc_e_recusada_sem_falar_com_a_sefaz(mock_client_cls, db_session):
    mock_client_cls.return_value.autorizar = AsyncMock()
    emissao = await _virar_nfce(db_session, await _criar_emissao_nfe_pendente(db_session), com_csc=False)

    assert await processar_uma_pendente_nfe(db_session, get_settings()) is True

    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.rejeitada
    assert "CSC" in emissao.erros
    mock_client_cls.return_value.autorizar.assert_not_called()


@patch("app.worker.SefazClient")
async def test_cancelamento_da_nfce_vai_para_o_servidor_da_nfce(mock_client_cls, db_session):
    mock_client_cls.return_value.registrar_evento = AsyncMock(return_value=RespostaEvento(
        registrado=True, c_stat="135", x_motivo="ok", protocolo="1", ret_evento=_ret_evento("135"),
    ))
    emissao = await _pedido_de_cancelamento(db_session)
    emissao.modelo = 65
    empresa = await db_session.get(Empresa, emissao.empresa_id)
    empresa.uf = "AP"
    await db_session.commit()

    await processar_um_cancelamento_pendente_nfe(db_session, get_settings())

    assert mock_client_cls.return_value.registrar_evento.call_args.kwargs["modelo"] == 65
