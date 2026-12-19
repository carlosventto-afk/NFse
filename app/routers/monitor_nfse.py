"""Monitor de NFS-e: notas emitidas e tomadas vindas do Ambiente de Dados Nacional."""
import calendar
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.conferencia_nfse import comparar_nota
from app.db import get_db
from app.models import Emissao, Empresa, MonitorNfse, NotaNacional, StatusEmissao
from app.schemas import MonitorNfseStatusOut, NotaNacionalOut
from app.security import ContextoAutenticado, get_empresa_ativa

router = APIRouter(prefix="/monitor-nfse", tags=["monitor-nfse"])

# "Atualizar agora" repetido nao vira rajada contra o governo.
INTERVALO_MINIMO = timedelta(minutes=1)

_PAPEIS = {"emitidas": ("prestador",), "tomadas": ("tomador", "intermediario")}
_CANCELADAS_AQUI = {
    StatusEmissao.cancelada, StatusEmissao.cancelamento_pendente, StatusEmissao.cancelamento_aguardando_confirmacao,
}


def _alertas(nota: NotaNacional, emissao: Emissao | None) -> list[str]:
    if emissao is None:
        return []
    alertas = comparar_nota(
        portal=nota.emitida_pelo_portal, valor=nota.valor_servico, doc_cliente=nota.tomador_doc or "",
        competencia=nota.competencia.isoformat(), valor_aqui=emissao.valor,
        doc_cliente_aqui=emissao.tomador_cpf_cnpj, competencia_aqui=emissao.competencia,
    )
    if nota.situacao != "autorizada" and StatusEmissao(emissao.status) not in _CANCELADAS_AQUI:
        alertas.append(f"{nota.situacao} no governo, mas aqui não")
    return alertas


async def _cnpj(session: AsyncSession, empresa_id: uuid.UUID) -> str:
    return (await session.get(Empresa, empresa_id)).cnpj


@router.get("", response_model=list[NotaNacionalOut])
async def listar(
    tipo: Literal["emitidas", "tomadas"],
    competencia: date | None = None,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> list[NotaNacionalOut]:
    """`competencia`: qualquer dia do mes; vazio = todas."""
    filtros = [
        NotaNacional.empresa_id == contexto.empresa_id,
        NotaNacional.cnpj == await _cnpj(session, contexto.empresa_id),
        NotaNacional.papel.in_(_PAPEIS[tipo]),
    ]
    if competencia is not None:
        ultimo = calendar.monthrange(competencia.year, competencia.month)[1]
        filtros.append(NotaNacional.competencia.between(competencia.replace(day=1), competencia.replace(day=ultimo)))
    notas = (await session.execute(
        select(NotaNacional).options(defer(NotaNacional.xml)).where(*filtros)
        .order_by(NotaNacional.emitida_em.desc(), NotaNacional.nsu.desc())
    )).scalars().all()

    emissoes: dict[str, Emissao] = {}
    if tipo == "emitidas" and notas:
        achadas = await session.execute(
            select(Emissao)
            .options(defer(Emissao.xml_nfse), defer(Emissao.xml_dps), defer(Emissao.resposta_bruta))
            .where(
                Emissao.empresa_id == contexto.empresa_id,
                Emissao.chave_acesso.in_(select(NotaNacional.chave_acesso).where(*filtros)),
            )
        )
        emissoes = {e.chave_acesso: e for e in achadas.scalars()}

    saida = []
    for nota in notas:
        emissao = emissoes.get(nota.chave_acesso)
        item = NotaNacionalOut.model_validate(nota)
        item.no_sistema = emissao is not None
        item.emissao_ref = f"{emissao.serie}/{emissao.numero}" if emissao else None
        item.alertas = _alertas(nota, emissao)
        saida.append(item)
    return saida


async def _status(session: AsyncSession, empresa_id: uuid.UUID) -> MonitorNfseStatusOut:
    monitor = await session.get(MonitorNfse, empresa_id)
    ilegiveis = (await session.execute(select(func.count()).select_from(NotaNacional).where(
        NotaNacional.empresa_id == empresa_id, NotaNacional.cnpj == await _cnpj(session, empresa_id),
        NotaNacional.papel == "ilegivel",
    ))).scalar_one()
    if monitor is None:  # o worker ainda nao passou por esta empresa
        return MonitorNfseStatusOut(
            ultima_consulta_em=None, consultando=True, novas=0, ultimo_erro=None, ilegiveis=ilegiveis)
    return MonitorNfseStatusOut(
        ultima_consulta_em=monitor.ultima_consulta_em,
        consultando=monitor.em_carga or monitor.proxima_consulta_em <= datetime.now(timezone.utc),
        novas=monitor.novas, ultimo_erro=monitor.ultimo_erro, ilegiveis=ilegiveis,
    )


@router.get("/status", response_model=MonitorNfseStatusOut)
async def status(
    contexto: ContextoAutenticado = Depends(get_empresa_ativa), session: AsyncSession = Depends(get_db),
) -> MonitorNfseStatusOut:
    return await _status(session, contexto.empresa_id)


@router.post("/atualizar", response_model=MonitorNfseStatusOut, status_code=202)
async def atualizar(
    contexto: ContextoAutenticado = Depends(get_empresa_ativa), session: AsyncSession = Depends(get_db),
) -> MonitorNfseStatusOut:
    """So adianta a consulta; quem fala com o governo e o worker."""
    agora = datetime.now(timezone.utc)
    monitor = await session.get(MonitorNfse, contexto.empresa_id)
    if monitor is not None and not monitor.em_carga and (
        monitor.ultima_consulta_em is None or agora - monitor.ultima_consulta_em >= INTERVALO_MINIMO
    ):
        monitor.proxima_consulta_em = agora
        await session.commit()
    return await _status(session, contexto.empresa_id)


@router.get("/{nota_id}/xml")
async def baixar_xml(
    nota_id: uuid.UUID, contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Response:
    nota = await session.get(NotaNacional, nota_id)
    if nota is None or nota.empresa_id != contexto.empresa_id:
        raise HTTPException(status_code=404)
    return Response(
        content=nota.xml, media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{nota.chave_acesso}.xml"'},
    )
