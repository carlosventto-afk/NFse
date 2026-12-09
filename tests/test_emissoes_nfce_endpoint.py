"""POST /emissoes-nfe com modelo 65 (NFC-e) e a numeração própria da NFC-e."""
from decimal import Decimal

import pytest

from app.config import get_settings
from app.crypto import cifrar
from app.models import EmissaoNfe, PapelUsuario
from app.security import criar_token
from tests.apoio import criar_empresa_e_token, criar_empresa_titular
from tests.test_emissoes_nfe_endpoint import _criar_cliente, _criar_produto, _requisitar


async def _empresa_com_csc(db_session, **kwargs):
    empresa, token = await criar_empresa_e_token(db_session, **kwargs)
    empresa.nfce_id_csc = "000001"
    empresa.nfce_csc_cifrado = cifrar("0123456789ABCDEF0123456789ABCDEF", get_settings().fernet_key)
    await db_session.commit()
    return empresa, token


async def _item(db_session, empresa):
    produto = await _criar_produto(db_session, empresa, valor_unitario_padrao=Decimal("116.00"))
    return [{"produto_id": str(produto.id), "quantidade": "1"}]


@pytest.mark.asyncio
async def test_nfce_sem_cliente_e_aceita_com_numeracao_propria(db_session):
    empresa, token = await _empresa_com_csc(db_session)
    empresa.serie_nfce, empresa.proximo_numero_nfce = "2", 40
    await db_session.commit()

    resposta = await _requisitar(
        db_session, "POST", "/api/emissoes-nfe", token,
        json={"modelo": 65, "itens": await _item(db_session, empresa), "indicador_presenca": 1,
              "forma_pagamento": "01"},
    )

    assert resposta.status_code == 201, resposta.text
    corpo = resposta.json()
    assert (corpo["modelo"], corpo["cliente_id"], corpo["serie"], corpo["numero"]) == (65, None, "2", 40)
    await db_session.refresh(empresa)
    assert (empresa.proximo_numero_nfce, empresa.proximo_numero_nfe) == (41, 1)


@pytest.mark.asyncio
async def test_nfce_com_cliente_identificado(db_session):
    empresa, token = await _empresa_com_csc(db_session)
    cliente = await _criar_cliente(db_session, empresa, uf="PA")

    resposta = await _requisitar(
        db_session, "POST", "/api/emissoes-nfe", token,
        json={"modelo": 65, "cliente_id": str(cliente.id), "itens": await _item(db_session, empresa),
              "indicador_presenca": 1},
    )

    assert resposta.status_code == 201, resposta.text
    assert resposta.json()["cliente_id"] == str(cliente.id)


@pytest.mark.asyncio
async def test_nfe_sem_cliente_e_recusada(db_session):
    empresa, token = await _empresa_com_csc(db_session)
    resposta = await _requisitar(
        db_session, "POST", "/api/emissoes-nfe", token, json={"itens": await _item(db_session, empresa)},
    )
    assert resposta.status_code == 422
    assert "cliente" in resposta.text.lower()


@pytest.mark.asyncio
async def test_nfce_sem_csc_configurado_e_recusada_sem_queimar_numero(db_session):
    empresa, token = await criar_empresa_e_token(db_session)
    resposta = await _requisitar(
        db_session, "POST", "/api/emissoes-nfe", token,
        json={"modelo": 65, "itens": await _item(db_session, empresa), "indicador_presenca": 1},
    )
    assert resposta.status_code == 422
    assert "CSC" in resposta.text
    await db_session.refresh(empresa)
    assert empresa.proximo_numero_nfce == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("presenca", [2, 3, 5, 9])
async def test_nfce_so_aceita_venda_presencial_ou_entrega(db_session, presenca):
    empresa, token = await _empresa_com_csc(db_session)
    resposta = await _requisitar(
        db_session, "POST", "/api/emissoes-nfe", token,
        json={"modelo": 65, "itens": await _item(db_session, empresa), "indicador_presenca": presenca},
    )
    assert resposta.status_code == 422


@pytest.mark.asyncio
async def test_nfce_com_entrega_em_domicilio_e_aceita(db_session):
    empresa, token = await _empresa_com_csc(db_session)
    resposta = await _requisitar(
        db_session, "POST", "/api/emissoes-nfe", token,
        json={"modelo": 65, "itens": await _item(db_session, empresa), "indicador_presenca": 4},
    )
    assert resposta.status_code == 201, resposta.text


@pytest.mark.asyncio
async def test_numeracao_da_nfce_e_independente_da_nfe(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    token = criar_token(titular, empresa_id=empresa.id, papel=PapelUsuario.admin)
    db_session.add(EmissaoNfe(empresa_id=empresa.id, modelo=55, serie="1", numero=90, status="autorizada",
                              cliente_id=(await _criar_cliente(db_session, empresa)).id))
    await db_session.commit()

    # NF-e série 1 nº 90 não impede a NFC-e série 1 de começar do 1
    resposta = await _requisitar(db_session, "PUT", "/api/empresas/numeracao-nfce", token,
                                 json={"serie": "1", "proximo_numero": 1})
    assert resposta.status_code == 200, resposta.text
    lida = await _requisitar(db_session, "GET", "/api/empresas/numeracao-nfce", token)
    assert lida.json() == {"serie": "1", "proximo_numero": 1}

    db_session.add(EmissaoNfe(empresa_id=empresa.id, modelo=65, serie="1", numero=5, status="autorizada"))
    await db_session.commit()
    recusada = await _requisitar(db_session, "PUT", "/api/empresas/numeracao-nfce", token,
                                 json={"serie": "1", "proximo_numero": 5})
    assert recusada.status_code == 422


@pytest.mark.asyncio
async def test_pdf_da_nfce_e_o_cupom_de_80_mm(db_session):
    from io import BytesIO

    from pypdf import PdfReader
    from reportlab.lib.units import mm

    from app.models import ItemEmissaoNfe, StatusEmissao
    from tests.test_danfe_nfce import _proc

    empresa, token = await _empresa_com_csc(db_session)
    produto = await _criar_produto(db_session, empresa)
    nfce = _proc()
    emissao = EmissaoNfe(empresa_id=empresa.id, modelo=65, serie="1", numero=3,
                         status=StatusEmissao.autorizada, xml_nfe=nfce)
    db_session.add(emissao)
    await db_session.flush()
    db_session.add(ItemEmissaoNfe(
        emissao_nfe_id=emissao.id, produto_id=produto.id, quantidade=Decimal("1"),
        valor_unitario=Decimal("116"), valor_total=Decimal("116"), cfop="5656",
    ))
    await db_session.commit()

    resposta = await _requisitar(db_session, "GET", f"/api/emissoes-nfe/{emissao.id}/pdf", token)

    assert resposta.status_code == 200, resposta.text
    assert resposta.content.startswith(b"%PDF")
    assert 'NFCe_1_3.pdf' in resposta.headers["content-disposition"]
    pagina = PdfReader(BytesIO(resposta.content)).pages[0]
    assert abs(float(pagina.mediabox.width) - 80 * mm) < 0.5
    assert "CONSUMIDOR NÃO IDENTIFICADO" in pagina.extract_text()
