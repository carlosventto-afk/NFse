"""Modelos dos documentos de entrada (NF-e e CT-e recebidos)."""
import pytest
from sqlalchemy.exc import IntegrityError

from app.models import DocumentoEntrada
from tests.apoio import criar_empresa_titular

CHAVE = "3" * 44


async def test_documento_entrada_unico_por_empresa_tipo_chave(db_session):
    empresa, _ = await criar_empresa_titular(db_session)
    for nsu in (1, 2):
        db_session.add(DocumentoEntrada(
            empresa_id=empresa.id, tipo="nfe", chave_acesso=CHAVE, nsu=nsu, situacao_xml="resumo",
        ))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_padroes_da_empresa(db_session):
    empresa, _ = await criar_empresa_titular(db_session)
    await db_session.refresh(empresa)
    assert empresa.entrada_ativa is False
    assert empresa.entrada_dias_guarda == 30
    assert empresa.entrada_dias_pos_envio == 30
