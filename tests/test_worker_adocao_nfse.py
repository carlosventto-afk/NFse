"""Nota encontrada na SEFIN pelo numero so e aceita se for a MESMA lancada aqui.

Caso real (07/11/2026): o portal do governo usava a mesma serie/numero que o
sistema; a retentativa achou a nota do portal (outro valor, outro cliente) e
gravou a nossa como autorizada, com a venda sem emitir."""
import base64
import gzip
import json

import pytest

import app.worker as worker
from app.models import StatusEmissao
from nfse_core import SefinError
from tests.test_worker import _empresa_e_emissao_pendente

CHAVE = "7" * 50


def _nfse(
    valor="49.90", doc="<CPF>98765432100</CPF>", competencia="2026-08-01", aplic="NFSeKit/1.0", proc="1",
) -> bytes:
    toma = f"<toma>{doc}<xNome>Cliente</xNome></toma>" if doc else ""
    return (
        '<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse"><infNFSe>'
        f"<verAplic>SefinNacional_1.6.0</verAplic><procEmi>{proc}</procEmi>"
        "<valores><vLiq>1.00</vLiq></valores>"
        f"<DPS><infDPS><verAplic>{aplic}</verAplic><dCompet>{competencia}</dCompet>{toma}"
        f"<valores><vServPrest><vServ>{valor}</vServ></vServPrest></valores>"
        "</infDPS></DPS></infNFSe></NFSe>"
    ).encode()


def _b64(xml: bytes) -> str:
    return base64.b64encode(gzip.compress(xml)).decode()


def _instalar_cliente(monkeypatch, *, na_dps=None, na_nfse=None) -> dict:
    """`na_dps`: XML que ja vem na consulta da DPS. `na_nfse`: XML (ou excecao)
    devolvido por GET /nfse/{chave}; a SEFIN Nacional so manda a chave na DPS."""
    chamadas = {"emitir": 0, "nfse": 0}

    class ClienteFalso:
        def __init__(self, *args, **kwargs):
            pass

        async def consultar_dps(self, dps_id):
            resposta = {"_http_status": 200, "chaveAcesso": CHAVE}
            if na_dps:
                resposta["nfseXmlGZipB64"] = _b64(na_dps)
            return resposta

        async def consultar_nfse(self, chave):
            assert chave == CHAVE
            chamadas["nfse"] += 1
            if isinstance(na_nfse, Exception):
                raise na_nfse
            resposta = {"_http_status": 200, "chaveAcesso": CHAVE}
            if na_nfse:
                resposta["nfseXmlGZipB64"] = _b64(na_nfse)
            return resposta

        async def emitir_dps(self, xml):
            chamadas["emitir"] += 1
            return {"_http_status": 201, "chaveAcesso": "1" * 50}

        async def close(self):
            pass

    monkeypatch.setattr(worker, "sign_dps", lambda xml, pfx, senha: b"<DPS assinada/>")
    monkeypatch.setattr(worker, "SefinClient", ClienteFalso)
    return chamadas


async def _processar(db_session, **kwargs):
    emissao = await _empresa_e_emissao_pendente(db_session, dps_id="DPS" + "9" * 42, **kwargs)
    assert await worker.processar_uma_pendente(db_session) is True
    await db_session.refresh(emissao)
    return emissao


@pytest.mark.asyncio
@pytest.mark.parametrize("xml, trecho", [
    (_nfse(valor="500.00"), "valor"),
    (_nfse(doc="<CPF>11122233344</CPF>"), "cliente"),
    (_nfse(doc=""), "cliente"),
    (_nfse(competencia="2026-07-01"), "competência"),
    (_nfse(aplic="EmissorWeb_1.6.0.0", proc="2"), "portal"),
])
async def test_nota_de_outra_venda_nao_e_adotada(db_session, monkeypatch, xml, trecho):
    chamadas = _instalar_cliente(monkeypatch, na_nfse=xml)

    emissao = await _processar(db_session)

    assert chamadas["emitir"] == 0
    assert emissao.status == StatusEmissao.rejeitada
    assert emissao.chave_acesso is None
    assert emissao.xml_nfse is None
    (erro,) = json.loads(emissao.erros)
    assert erro["codigo"] == "NUMERO_JA_USADO"
    assert trecho in erro["titulo"]
    assert CHAVE in erro["titulo"]
    # Tentar de novo com o mesmo numero daria sempre no mesmo lugar.
    assert emissao.proxima_tentativa_em is None
    assert CHAVE in emissao.resposta_bruta


@pytest.mark.asyncio
async def test_a_mesma_nota_e_adotada_com_o_xml_buscado_pela_chave(db_session, monkeypatch):
    xml = _nfse()
    chamadas = _instalar_cliente(monkeypatch, na_nfse=xml)

    emissao = await _processar(db_session)

    assert chamadas == {"emitir": 0, "nfse": 1}
    assert emissao.status == StatusEmissao.autorizada
    assert emissao.chave_acesso == CHAVE
    assert emissao.xml_nfse == xml


@pytest.mark.asyncio
async def test_xml_que_ja_vem_na_consulta_da_dps_dispensa_a_segunda_busca(db_session, monkeypatch):
    chamadas = _instalar_cliente(monkeypatch, na_dps=_nfse())

    emissao = await _processar(db_session)

    assert chamadas["nfse"] == 0
    assert emissao.status == StatusEmissao.autorizada


@pytest.mark.asyncio
async def test_nota_sem_cliente_identificado_dos_dois_lados_e_adotada(db_session, monkeypatch):
    _instalar_cliente(monkeypatch, na_nfse=_nfse(doc=""))

    emissao = await _processar(db_session, tomador_cpf_cnpj=None)

    assert emissao.status == StatusEmissao.autorizada


@pytest.mark.asyncio
@pytest.mark.parametrize("resposta", [SefinError("fora do ar"), None, b"isto nao e xml", b"<NFSe/>"])
async def test_sem_conseguir_conferir_nao_adota_nem_reenvia(db_session, monkeypatch, resposta):
    chamadas = _instalar_cliente(monkeypatch, na_nfse=resposta)

    emissao = await _processar(db_session)

    assert chamadas["emitir"] == 0
    assert emissao.status == StatusEmissao.rejeitada
    assert emissao.chave_acesso is None
    assert json.loads(emissao.erros)[0]["codigo"] == "CONSULTA_DPS"
    assert emissao.proxima_tentativa_em is not None


@pytest.mark.asyncio
async def test_nota_autorizada_perde_o_erro_da_tentativa_anterior(db_session, monkeypatch):
    _instalar_cliente(monkeypatch, na_nfse=_nfse())
    emissao = await _empresa_e_emissao_pendente(db_session, dps_id="DPS" + "9" * 42)
    emissao.erros = json.dumps([{"codigo": "E0008", "titulo": "recusa antiga"}])
    await db_session.commit()

    await worker.processar_uma_pendente(db_session)

    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.autorizada
    assert emissao.erros is None
