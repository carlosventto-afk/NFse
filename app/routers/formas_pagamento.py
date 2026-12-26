import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import FormaPagamento
from app.schemas import FormaPagamentoAtualizarIn, FormaPagamentoIn, FormaPagamentoOut
from app.security import ContextoAutenticado, get_empresa_ativa

router = APIRouter(prefix="/formas-pagamento", tags=["formas-pagamento"])

PADROES = [
    ("Dinheiro", "01"), ("Cartão de crédito", "03"), ("Cartão de débito", "04"),
    ("PIX", "17"), ("Boleto bancário", "15"), ("Outros", "99"),
]


async def garantir_formas_padrao(session: AsyncSession, empresa_id: uuid.UUID) -> None:
    """Empresa sem nenhuma forma cadastrada recebe os padroes. ON CONFLICT
    DO NOTHING deixa duas listagens simultaneas nao duplicarem."""
    existe = await session.scalar(
        select(FormaPagamento.id).where(FormaPagamento.empresa_id == empresa_id).limit(1)
    )
    if existe is not None:
        return
    await session.execute(
        pg_insert(FormaPagamento)
        .values([{"id": uuid.uuid4(), "empresa_id": empresa_id, "nome": nome, "codigo_tpag": tpag}
                 for nome, tpag in PADROES])
        .on_conflict_do_nothing(constraint="uq_forma_pagamento_empresa_nome")
    )
    await session.commit()


async def _da_empresa(session: AsyncSession, forma_id: uuid.UUID, empresa_id: uuid.UUID) -> FormaPagamento:
    forma = await session.get(FormaPagamento, forma_id)
    if forma is None or forma.empresa_id != empresa_id:
        raise HTTPException(status_code=404)
    return forma


@router.get("", response_model=list[FormaPagamentoOut])
async def listar_formas_pagamento(
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> list[FormaPagamento]:
    await garantir_formas_padrao(session, contexto.empresa_id)
    stmt = (
        select(FormaPagamento)
        .where(FormaPagamento.empresa_id == contexto.empresa_id)
        .order_by(FormaPagamento.nome)
    )
    return list((await session.execute(stmt)).scalars().all())


@router.post("", response_model=FormaPagamentoOut, status_code=201)
async def criar_forma_pagamento(
    dados: FormaPagamentoIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> FormaPagamento:
    forma = FormaPagamento(empresa_id=contexto.empresa_id, **dados.model_dump())
    session.add(forma)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Já existe uma forma de pagamento com esse nome")
    await session.refresh(forma)
    return forma


@router.put("/{forma_id}", response_model=FormaPagamentoOut)
async def atualizar_forma_pagamento(
    forma_id: uuid.UUID,
    dados: FormaPagamentoAtualizarIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> FormaPagamento:
    forma = await _da_empresa(session, forma_id, contexto.empresa_id)
    for campo, valor in dados.model_dump().items():
        setattr(forma, campo, valor)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Já existe uma forma de pagamento com esse nome")
    await session.refresh(forma)
    return forma


@router.delete("/{forma_id}", status_code=204)
async def inativar_forma_pagamento(
    forma_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Response:
    forma = await _da_empresa(session, forma_id, contexto.empresa_id)
    forma.ativo = False
    await session.commit()
    return Response(status_code=204)
