"""Pedidos de servico: emissoes NFS-e em `aguardando_emissao`.

O numero/serie so e reservado na aprovacao (nao na criacao), para que
pedidos recusados nao queimem numeracao. Nenhuma funcao aqui commita.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Emissao, Empresa, OrigemEmissao, StatusEmissao
from app.numeracao import reservar_proximo_numero


async def garantir_numero(session: AsyncSession, emissao: Emissao) -> None:
    if emissao.numero is None:
        emissao.serie, emissao.numero = await reservar_proximo_numero(session, emissao.empresa_id)


async def aprovar_pedido(session: AsyncSession, emissao: Emissao) -> bool:
    if emissao.status != StatusEmissao.aguardando_emissao:
        return False
    await garantir_numero(session, emissao)
    emissao.status = StatusEmissao.pendente
    emissao.erros = None
    emissao.tentativas_reemissao = 0
    emissao.proxima_tentativa_em = None
    return True


async def criar_pedido_servico(
    session: AsyncSession,
    empresa: Empresa,
    *,
    origem: OrigemEmissao,
    cliente_id: uuid.UUID,
    stone_charge_id: str | None,
    descricao: str,
    valor: Decimal,
    competencia: date,
    data_vencimento: date | None,
    produto: str | None,
    tipo_produto: str | None,
    bandeira: str | None,
    codigo_autorizacao: str | None,
    dh_emi_original: datetime | None,
    criada_por_usuario_id: uuid.UUID | None,
) -> Emissao:
    emissao = Emissao(
        empresa_id=empresa.id,
        origem=origem,
        stone_charge_id=stone_charge_id,
        status=StatusEmissao.aguardando_emissao,
        serie=None,
        numero=None,
        cliente_id=cliente_id,
        descricao=descricao,
        valor=valor,
        competencia=competencia,
        data_vencimento=data_vencimento,
        produto=produto,
        tipo_produto=tipo_produto,
        bandeira=bandeira,
        codigo_autorizacao=codigo_autorizacao,
        dh_emi_original=dh_emi_original,
        criada_por_usuario_id=criada_por_usuario_id,
    )
    session.add(emissao)
    if empresa.modo_emissao_stone == "automatico":
        await aprovar_pedido(session, emissao)
    return emissao
