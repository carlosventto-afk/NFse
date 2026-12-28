"""Pedidos de servico (NFS-e em `aguardando_emissao`) vindos de CSV/Stone.

A numeracao so e reservada na aprovacao. Aprovar/recusar/reabrir travam as
linhas (`FOR UPDATE`, ordenadas por id) para que um duplo clique concorrente
nao reserve dois numeros para o mesmo pedido.
"""
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import Cliente, Emissao, Empresa, OrigemEmissao, StatusEmissao
from app.pedidos_servico import aprovar_pedido
from app.schemas import (
    ConfiguracaoPedidosIn, ConfiguracaoPedidosOut, PedidoServicoAtualizarIn, PedidoServicoOut,
    PedidosIdsIn, PedidosLoteOut,
)
from app.security import ContextoAutenticado, exigir_admin_empresa, get_empresa_ativa

router = APIRouter(prefix="/pedidos-servico", tags=["pedidos-servico"])

# O enum so tem `csv` por ora; pedidos da Stone entram quando ganharem origem propria.
_ORIGENS = [OrigemEmissao.csv]
_STATUS_LISTA = {"aguardando": StatusEmissao.aguardando_emissao, "recusado": StatusEmissao.recusado}


def _para_saida(emissao: Emissao, cliente_nome: str | None) -> PedidoServicoOut:
    saida = PedidoServicoOut.model_validate(emissao)
    saida.cliente_nome = cliente_nome
    return saida


async def _travar(session: AsyncSession, empresa_id: uuid.UUID, ids: list[uuid.UUID]) -> list[Emissao]:
    stmt = (
        select(Emissao)
        .where(Emissao.id.in_(ids), Emissao.empresa_id == empresa_id, Emissao.origem.in_(_ORIGENS))
        .order_by(Emissao.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    travadas = list((await session.execute(stmt)).scalars().all())
    # Lock em ordem de id (evita deadlock), mas o processamento segue a ordem
    # da venda para que os numeros reservados acompanhem a data.
    return sorted(travadas, key=lambda e: (e.data_vencimento or date.max, e.criada_em))


@router.get("", response_model=list[PedidoServicoOut])
async def listar_pedidos(
    status: Literal["aguardando", "recusado"] = Query(default="aguardando"),
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> list[PedidoServicoOut]:
    stmt = (
        select(Emissao, Cliente.nome)
        .outerjoin(Cliente, Cliente.id == Emissao.cliente_id)
        .where(
            Emissao.empresa_id == contexto.empresa_id,
            Emissao.origem.in_(_ORIGENS),
            Emissao.status == _STATUS_LISTA[status],
        )
        .order_by(Emissao.data_vencimento, Emissao.criada_em)
    )
    return [_para_saida(e, nome) for e, nome in (await session.execute(stmt)).all()]


@router.get("/configuracao", response_model=ConfiguracaoPedidosOut)
async def ler_configuracao(
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> ConfiguracaoPedidosOut:
    empresa = await session.get(Empresa, contexto.empresa_id)
    return ConfiguracaoPedidosOut(modo_emissao=empresa.modo_emissao_stone)


@router.put("/configuracao", response_model=ConfiguracaoPedidosOut)
async def alterar_configuracao(
    dados: ConfiguracaoPedidosIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> ConfiguracaoPedidosOut:
    empresa = await session.get(Empresa, contexto.empresa_id)
    empresa.modo_emissao_stone = dados.modo_emissao
    await session.commit()
    return ConfiguracaoPedidosOut(modo_emissao=empresa.modo_emissao_stone)


@router.patch("/{pedido_id}", response_model=PedidoServicoOut)
async def atualizar_pedido(
    pedido_id: uuid.UUID,
    dados: PedidoServicoAtualizarIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> PedidoServicoOut:
    pedidos = await _travar(session, contexto.empresa_id, [pedido_id])
    if not pedidos:
        raise HTTPException(status_code=404, detail="Pedido nao encontrado")
    pedido = pedidos[0]
    if pedido.status != StatusEmissao.aguardando_emissao:
        raise HTTPException(status_code=409, detail="So e possivel editar pedidos aguardando emissao")
    campos = dados.model_fields_set
    if "cliente_id" in campos and dados.cliente_id is not None:
        cliente = await session.get(Cliente, dados.cliente_id)
        if cliente is None or cliente.empresa_id != contexto.empresa_id:
            raise HTTPException(status_code=422, detail="Cliente invalido para esta empresa")
        pedido.cliente_id = cliente.id
        # O envio direto monta a DPS a partir de tomador_*, nao de cliente_id:
        # copia os dados do cliente (o cliente padrao do CSV = consumidor sem tomador).
        if cliente.eh_padrao_csv:
            pedido.tomador_cpf_cnpj = pedido.tomador_nome = pedido.tomador_email = None
        else:
            pedido.tomador_cpf_cnpj = cliente.cpf_cnpj
            pedido.tomador_nome = cliente.nome
            pedido.tomador_email = cliente.email
    if "descricao" in campos and dados.descricao is not None:
        pedido.descricao = dados.descricao
    await session.commit()
    await session.refresh(pedido)
    nome = None
    if pedido.cliente_id is not None:
        cliente = await session.get(Cliente, pedido.cliente_id)
        nome = cliente.nome if cliente else None
    return _para_saida(pedido, nome)


async def _processar_lote(
    dados: PedidosIdsIn, contexto: ContextoAutenticado, session: AsyncSession, transicao,
) -> PedidosLoteOut:
    ids = list(dict.fromkeys(dados.ids))
    pedidos = await _travar(session, contexto.empresa_id, ids)
    processadas = 0
    for pedido in pedidos:
        if await transicao(session, pedido):
            processadas += 1
    await session.commit()
    return PedidosLoteOut(processadas=processadas, puladas=len(dados.ids) - processadas)


async def _recusar(session: AsyncSession, pedido: Emissao) -> bool:
    if pedido.status != StatusEmissao.aguardando_emissao:
        return False
    pedido.status = StatusEmissao.recusado
    return True


async def _reabrir(session: AsyncSession, pedido: Emissao) -> bool:
    if pedido.status != StatusEmissao.recusado:
        return False
    pedido.status = StatusEmissao.aguardando_emissao
    return True


@router.post("/aprovar", response_model=PedidosLoteOut)
async def aprovar_pedidos(
    dados: PedidosIdsIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> PedidosLoteOut:
    return await _processar_lote(dados, contexto, session, aprovar_pedido)


@router.post("/recusar", response_model=PedidosLoteOut)
async def recusar_pedidos(
    dados: PedidosIdsIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> PedidosLoteOut:
    return await _processar_lote(dados, contexto, session, _recusar)


@router.post("/reabrir", response_model=PedidosLoteOut)
async def reabrir_pedidos(
    dados: PedidosIdsIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> PedidosLoteOut:
    return await _processar_lote(dados, contexto, session, _reabrir)
