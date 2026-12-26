"""Endpoints da NF-e modelo 55 (mercadorias).

Espelha app/routers/emissoes.py (NFS-e): a criacao so grava a linha em
`pendente` -- quem monta, assina e envia a SEFAZ e o worker
(processar_uma_pendente_nfe em app/worker.py), do mesmo jeito que a NFS-e.
Mesma semantica de status da NFS-e: `pendente` e a fila automatica do
worker; `aguardando_emissao` (rascunho que o worker ignora) nao e usado aqui.
"""
import json
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from cryptography.fernet import InvalidToken

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.nfe_builder import _arredondar
from app.config import get_settings
from app.crypto import decifrar
from app.danfe_nfce import gerar_danfe_nfce
from app.danfe_nfe import gerar_danfe_fallback
from app.db import get_db
from app.models import (
    Cliente, EmissaoNfe, Empresa, FormaPagamento, ItemEmissaoNfe, Produto, RascunhoNfe, StatusEmissao,
)
from app.numeracao import reservar_proximo_numero_nfce, reservar_proximo_numero_nfe
from app.schemas import (
    VALOR_MAXIMO, CancelarEmissaoNfeIn, EmissaoNfeIn, EmissaoNfeOut, ItemEmissaoNfeOut, StatusSefazOut,
)
from app.security import ContextoAutenticado, exigir_admin_empresa, get_empresa_ativa
from nfe_core import AmbienteEnum as AmbienteNfe
from nfe_core import SefazClient
from nfe_core.webservices import CODIGO_UF, URLS_NFCE_POR_UF, autorizador_da_uf
from nfse_core import CertificateError

router = APIRouter(prefix="/emissoes-nfe", tags=["emissoes-nfe"])


async def _obter_emissao_da_empresa(
    session: AsyncSession, emissao_id: uuid.UUID, empresa_id: uuid.UUID,
) -> EmissaoNfe:
    emissao = await session.get(EmissaoNfe, emissao_id)
    if emissao is None or emissao.empresa_id != empresa_id:
        raise HTTPException(status_code=404)
    return emissao


async def _serializar(session: AsyncSession, emissoes: list[EmissaoNfe]) -> list[EmissaoNfeOut]:
    # Sem relationship ORM entre EmissaoNfe e ItemEmissaoNfe (ver danfe_nfe.py):
    # uma unica consulta pros itens de todas as emissoes, agrupados aqui.
    itens_por_emissao: dict[uuid.UUID, list[ItemEmissaoNfe]] = defaultdict(list)
    if emissoes:
        itens = (await session.execute(
            select(ItemEmissaoNfe)
            .where(ItemEmissaoNfe.emissao_nfe_id.in_([e.id for e in emissoes]))
            .order_by(ItemEmissaoNfe.id)
        )).scalars().all()
        for item in itens:
            itens_por_emissao[item.emissao_nfe_id].append(item)

    saida = []
    for emissao in emissoes:
        out = EmissaoNfeOut.model_validate(emissao)
        out.itens = [ItemEmissaoNfeOut.model_validate(i) for i in itens_por_emissao[emissao.id]]
        saida.append(out)
    return saida


@router.get("/sefaz/status", response_model=StatusSefazOut)
async def testar_conexao_sefaz(
    modelo: int = Query(55),
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> StatusSefazOut:
    """Consulta o status do serviço da NF-e (modelo 55) ou da NFC-e (65) na
    SEFAZ da empresa, no ambiente daquele modelo, com o certificado dela.
    Não emite nada: confirma certificado, cadeia TLS e endereço antes da
    primeira nota. NF-e e NFC-e usam servidores diferentes."""
    if modelo not in (55, 65):
        raise HTTPException(status_code=422, detail="modelo deve ser 55 (NF-e) ou 65 (NFC-e)")
    empresa = await session.get(Empresa, contexto.empresa_id)
    uf = (empresa.uf or "").strip().upper()
    if uf not in CODIGO_UF:
        raise HTTPException(status_code=422, detail="Preencha a UF da empresa (dados da NF-e) antes de testar")
    ambiente = AmbienteNfe(empresa.ambiente_do_modelo(modelo).value)
    base = dict(ambiente=ambiente.value, autorizador=autorizador_da_uf(uf))
    if modelo == 65 and uf not in URLS_NFCE_POR_UF:
        return StatusSefazOut(
            **base, em_operacao=False,
            mensagem=f"Emissão de NFC-e ainda não disponível para {uf} neste sistema",
        )
    settings = get_settings()
    try:
        pfx = decifrar(empresa.certificado_pfx_cifrado, settings.fernet_key)
        senha = (
            decifrar(empresa.certificado_senha_cifrada, settings.fernet_key)
            if empresa.certificado_senha_cifrada else None
        )
        cliente = SefazClient(pfx, senha)
    except (CertificateError, InvalidToken, ValueError) as exc:
        return StatusSefazOut(**base, em_operacao=False, mensagem=f"Certificado inutilizável: {exc or 'recadastre o certificado'}")
    try:
        resposta = await cliente.status_servico(uf, ambiente, c_uf=CODIGO_UF[uf], modelo=modelo)
    except Exception as exc:
        return StatusSefazOut(**base, em_operacao=False, mensagem=f"Sem resposta da SEFAZ: {exc}")
    return StatusSefazOut(
        **base, em_operacao=resposta.em_operacao, codigo=resposta.c_stat,
        mensagem=resposta.x_motivo or "SEFAZ não informou o motivo",
    )


async def resolver_forma_pagamento(
    session: AsyncSession, empresa_id: uuid.UUID, dados: EmissaoNfeIn,
) -> dict:
    """Colunas de pagamento da emissao. Com `forma_pagamento_id`, copia os dados
    da forma ativa da empresa; sem ele, so o codigo tPag enviado."""
    if dados.forma_pagamento_id is None:
        return {"forma_pagamento": dados.forma_pagamento, "nome_pagamento": None,
                "cnpj_credenciadora": None, "bandeira_pagamento": None}
    forma = await session.get(FormaPagamento, dados.forma_pagamento_id)
    if forma is None or forma.empresa_id != empresa_id or not forma.ativo:
        raise HTTPException(status_code=422, detail="Forma de pagamento não encontrada ou inativa")
    return {"forma_pagamento": forma.codigo_tpag, "nome_pagamento": forma.nome,
            "cnpj_credenciadora": forma.cnpj_credenciadora, "bandeira_pagamento": forma.bandeira}


async def _validar_pedido(
    session: AsyncSession, empresa_id: uuid.UUID, dados: EmissaoNfeIn,
) -> tuple[Cliente | None, list[dict]]:
    """Valida cliente, CSC (NFC-e) e produtos e resolve preco/CFOP de cada
    item. Mesma regra para criar e para corrigir uma nota rejeitada."""
    cliente = None
    if dados.cliente_id is not None:
        cliente = await session.get(Cliente, dados.cliente_id)
        if cliente is None or cliente.empresa_id != empresa_id:
            raise HTTPException(status_code=404, detail="Cliente nao encontrado")
        if not cliente.ativo:
            raise HTTPException(status_code=422, detail="Cliente inativo")
    if dados.modelo == 65:
        empresa = await session.get(Empresa, empresa_id)
        if not empresa.nfce_csc_configurado:
            raise HTTPException(
                status_code=422,
                detail="Cadastre o CSC da NFC-e (Configuracoes > NF-e > NFC-e) antes de emitir NFC-e",
            )

    ids_produtos = {item.produto_id for item in dados.itens}
    produtos_por_id = {
        produto.id: produto
        for produto in (await session.execute(
            select(Produto).where(Produto.id.in_(ids_produtos), Produto.empresa_id == empresa_id)
        )).scalars().all()
    }
    if len(produtos_por_id) != len(ids_produtos):
        raise HTTPException(status_code=404, detail="Produto nao encontrado")

    # Resolve preco e CFOP AGORA, com exatamente a mesma regra de
    # app/adapters/nfe_builder.py:_montar_item. O worker (_montar_e_assinar_nfe)
    # le ItemEmissaoNfe.valor_unitario/.cfop de volta e os repassa ao builder
    # como overrides ja resolvidos -- nao reaplica fallback nenhum. Assim o
    # preco fica congelado no momento do pedido, mesmo que o cadastro do
    # produto mude depois.
    itens_resolvidos = []
    for n_item, item in enumerate(dados.itens, start=1):
        produto = produtos_por_id[item.produto_id]
        if not produto.ativo:
            raise HTTPException(status_code=422, detail=f"Item {n_item}: produto '{produto.descricao}' esta inativo")
        valor_unitario = item.valor_unitario_override
        if valor_unitario is None:
            valor_unitario = produto.valor_unitario_padrao
        if valor_unitario is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Item {n_item}: produto '{produto.descricao}' nao tem valor_unitario_padrao "
                    "cadastrado e o item nao informou valor_unitario_override"
                ),
            )
        valor_total = _arredondar(item.quantidade * valor_unitario)
        if valor_total > VALOR_MAXIMO:
            raise HTTPException(status_code=422, detail=f"Item {n_item}: valor_total excede o maximo permitido")
        itens_resolvidos.append(dict(
            produto_id=item.produto_id,
            quantidade=item.quantidade,
            valor_unitario=valor_unitario,
            valor_total=valor_total,
            cfop=item.cfop_override or produto.cfop_padrao,
            aliquota_interna_destino=item.aliquota_interna_destino,
        ))
    return cliente, itens_resolvidos


@router.post("", response_model=EmissaoNfeOut, status_code=201)
async def criar_emissao_nfe(
    dados: EmissaoNfeIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> EmissaoNfeOut:
    rascunho = None
    if dados.rascunho_id is not None:
        # FOR UPDATE: duas emissoes simultaneas do mesmo rascunho se
        # serializam aqui; a segunda ja nao o encontra e recebe 409 -- nunca
        # duas notas (resposta perdida + novo clique).
        rascunho = (await session.execute(
            select(RascunhoNfe)
            .where(RascunhoNfe.id == dados.rascunho_id, RascunhoNfe.empresa_id == contexto.empresa_id)
            .with_for_update()
        )).scalar_one_or_none()
        if rascunho is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Esta nota já foi emitida a partir deste rascunho, ou ele foi excluído "
                    "— confira em Notas NF-e antes de emitir de novo"
                ),
            )
    cliente, itens_resolvidos = await _validar_pedido(session, contexto.empresa_id, dados)
    pagamento = await resolver_forma_pagamento(session, contexto.empresa_id, dados)

    # So reserva o numero depois de validar tudo -- nada de queimar numero
    # numa requisicao que vai ser recusada.
    reservar = reservar_proximo_numero_nfce if dados.modelo == 65 else reservar_proximo_numero_nfe
    serie, numero = await reservar(session, contexto.empresa_id)
    emissao = EmissaoNfe(
        empresa_id=contexto.empresa_id,
        modelo=dados.modelo,
        cliente_id=cliente.id if cliente else None,
        serie=serie,
        numero=numero,
        status=StatusEmissao.pendente,
        natureza_operacao=dados.natureza_operacao.strip().upper(),
        indicador_presenca=dados.indicador_presenca,
        modalidade_frete=dados.modalidade_frete,
        informacoes_complementares=(dados.informacoes_complementares or "").strip() or None,
        **pagamento,
    )
    session.add(emissao)
    await session.flush()

    # O worker ordena os itens por ItemEmissaoNfe.id pra numerar o nItem; com
    # uuid4 aleatorio a ordem do pedido se perderia. Ids gerados e ORDENADOS
    # (Python e Postgres comparam uuid pelos mesmos 16 bytes big-endian)
    # preservam a ordem do pedido sem coluna extra.
    ids_itens = sorted(uuid.uuid4() for _ in itens_resolvidos)
    for id_item, item in zip(ids_itens, itens_resolvidos):
        session.add(ItemEmissaoNfe(id=id_item, emissao_nfe_id=emissao.id, **item))
    if rascunho is not None:
        await session.delete(rascunho)
    await session.commit()
    await session.refresh(emissao)
    return (await _serializar(session, [emissao]))[0]


@router.get("", response_model=list[EmissaoNfeOut])
async def listar_emissoes_nfe(
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> list[EmissaoNfeOut]:
    stmt = (
        select(EmissaoNfe)
        .where(EmissaoNfe.empresa_id == contexto.empresa_id)
        .order_by(EmissaoNfe.criado_em.desc())
    )
    emissoes = list((await session.execute(stmt)).scalars().all())
    return await _serializar(session, emissoes)


@router.get("/{emissao_id}/xml")
async def baixar_xml_nfe(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Response:
    emissao = await _obter_emissao_da_empresa(session, emissao_id, contexto.empresa_id)
    # Sem restricao de status (mesma filosofia de _obter_xml da NFS-e): o XML
    # enviado vale como evidencia ate numa nota rejeitada. So nao existe
    # antes da primeira tentativa do worker.
    if emissao.xml_nfe is None:
        raise HTTPException(status_code=404, detail="XML nao disponivel para esta emissao")
    return Response(
        content=emissao.xml_nfe, media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="NFe_{emissao.serie}_{emissao.numero}.xml"'},
    )


@router.get("/{emissao_id}/pdf")
async def baixar_pdf_nfe(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Response:
    emissao = await _obter_emissao_da_empresa(session, emissao_id, contexto.empresa_id)
    if emissao.status != StatusEmissao.autorizada:
        raise HTTPException(status_code=404, detail="Nota nao autorizada")

    empresa = await session.get(Empresa, emissao.empresa_id)
    cliente = await session.get(Cliente, emissao.cliente_id) if emissao.cliente_id else None
    itens_db = (await session.execute(
        select(ItemEmissaoNfe).where(ItemEmissaoNfe.emissao_nfe_id == emissao.id).order_by(ItemEmissaoNfe.id)
    )).scalars().all()
    itens = [(item, await session.get(Produto, item.produto_id)) for item in itens_db]
    if emissao.modelo == 65 and emissao.xml_nfe:
        # Cupom de 80 mm para impressora térmica, montado do XML autorizado.
        pdf = gerar_danfe_nfce(emissao.xml_nfe)
    else:
        pdf = gerar_danfe_fallback(emissao, empresa, cliente, itens)
    prefixo = "NFCe" if emissao.modelo == 65 else "NFe"
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{prefixo}_{emissao.serie}_{emissao.numero}.pdf"'},
    )


@router.post("/{emissao_id}/cancelar", response_model=EmissaoNfeOut)
async def cancelar_emissao_nfe(
    emissao_id: uuid.UUID,
    dados: CancelarEmissaoNfeIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> EmissaoNfeOut:
    emissao = await _obter_emissao_da_empresa(session, emissao_id, contexto.empresa_id)
    # erro_cancelamento: um pedido anterior falhou e a nota continua
    # autorizada na SEFAZ -- pode pedir de novo.
    if emissao.status not in (StatusEmissao.autorizada, StatusEmissao.erro_cancelamento):
        raise HTTPException(
            status_code=409,
            detail=f"So e possivel cancelar uma NF-e autorizada (status atual: {emissao.status})",
        )
    # So registra o pedido; o worker (processar_um_cancelamento_pendente_nfe)
    # monta, assina e envia o evento 110111 a SEFAZ.
    emissao.status = StatusEmissao.cancelamento_pendente
    emissao.justificativa_cancelamento = dados.justificativa
    emissao.erros = None
    await session.commit()
    await session.refresh(emissao)
    return (await _serializar(session, [emissao]))[0]


@router.get("/{emissao_id}/xml-cancelamento")
async def baixar_xml_cancelamento_nfe(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """procEventoNFe do cancelamento: o comprovante a guardar junto da nota."""
    emissao = await _obter_emissao_da_empresa(session, emissao_id, contexto.empresa_id)
    if emissao.xml_cancelamento is None:
        raise HTTPException(status_code=404, detail="Esta NF-e nao tem cancelamento homologado")
    return Response(
        content=emissao.xml_cancelamento, media_type="application/xml",
        headers={
            "Content-Disposition": f'attachment; filename="NFe_{emissao.serie}_{emissao.numero}_cancelamento.xml"',
        },
    )


async def _travar_rejeitada(session: AsyncSession, emissao_id: uuid.UUID, empresa_id: uuid.UUID) -> EmissaoNfe:
    """Trava a nota (FOR UPDATE: o promotor de reemissao automatica do worker
    pode estar mexendo nela) e confere que ela pode ser corrigida/reenviada."""
    emissao = (await session.execute(
        select(EmissaoNfe).where(EmissaoNfe.id == emissao_id).with_for_update()
    )).scalar_one_or_none()
    if emissao is None or emissao.empresa_id != empresa_id:
        raise HTTPException(status_code=404)
    if emissao.status != StatusEmissao.rejeitada:
        raise HTTPException(
            status_code=409,
            detail=f"Só é possível corrigir ou reenviar uma nota rejeitada (situação atual: {emissao.status})",
        )
    if emissao.protocolo_autorizacao is not None:
        # Uso denegado: a SEFAZ registrou o numero; reenviar so repete a denegacao.
        raise HTTPException(status_code=409, detail="Nota com uso denegado não pode ser reenviada")
    return emissao


# Recusas do worker em que a SEFAZ pode ja ter autorizado a chave gravada
# (envio sem resposta, consulta sem conclusao). Corrigir os dados agora faria
# o banco divergir do XML que a SEFAZ autorizou; so "Reenviar" (que consulta
# antes de mandar de novo) e seguro.
CODIGOS_ESTADO_INCERTO = {
    "TRANSPORTE", "CONSULTA_NFE", "CONSULTA_INCONCLUSIVA", "AMBIENTE_DESCONHECIDO", "CHAVE_DIVERGENTE",
}
# NF-e mantem o dhEmi da criacao; a SEFAZ recusa data de emissao com mais
# de 30 dias (rejeicao 228). Margem de um dia.
DIAS_MAXIMOS_CORRECAO_NFE = 29


def _codigos_de_erro(emissao: EmissaoNfe) -> set[str]:
    try:
        return {str(e.get("codigo")) for e in json.loads(emissao.erros or "[]") if isinstance(e, dict)}
    except (ValueError, TypeError):
        return set()


def _conferir_pode_corrigir(emissao: EmissaoNfe) -> None:
    if emissao.chave_acesso and _codigos_de_erro(emissao) & CODIGOS_ESTADO_INCERTO:
        raise HTTPException(
            status_code=409,
            detail=(
                "A SEFAZ pode já ter recebido esta nota (o último envio ficou sem resposta). "
                "Use Reenviar: o sistema consulta a SEFAZ antes de mandar de novo"
            ),
        )
    if emissao.modelo == 55 and emissao.criado_em < datetime.now(timezone.utc) - timedelta(days=DIAS_MAXIMOS_CORRECAO_NFE):
        raise HTTPException(
            status_code=409,
            detail="NF-e criada há mais de 30 dias: a SEFAZ recusa a data de emissão. Emita uma nova nota",
        )


def _voltar_para_fila(emissao: EmissaoNfe) -> None:
    # Chave/XML gravados ficam: o worker consulta a SEFAZ antes de reenviar.
    emissao.status = StatusEmissao.pendente
    emissao.erros = None
    emissao.proxima_tentativa_em = None
    emissao.tentativas_reemissao = 0


@router.get("/{emissao_id}", response_model=EmissaoNfeOut)
async def obter_emissao_nfe(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> EmissaoNfeOut:
    emissao = await _obter_emissao_da_empresa(session, emissao_id, contexto.empresa_id)
    return (await _serializar(session, [emissao]))[0]


@router.put("/{emissao_id}", response_model=EmissaoNfeOut)
async def corrigir_emissao_nfe(
    emissao_id: uuid.UUID,
    dados: EmissaoNfeIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> EmissaoNfeOut:
    """Corrige uma nota rejeitada e a recoloca na fila com a MESMA serie e
    numero: rejeitada nunca passou a existir na SEFAZ."""
    emissao = await _travar_rejeitada(session, emissao_id, contexto.empresa_id)
    _conferir_pode_corrigir(emissao)
    if dados.modelo != emissao.modelo:
        raise HTTPException(status_code=422, detail="Não é possível trocar o modelo da nota ao corrigir")
    cliente, itens_resolvidos = await _validar_pedido(session, contexto.empresa_id, dados)
    pagamento = await resolver_forma_pagamento(session, contexto.empresa_id, dados)

    emissao.cliente_id = cliente.id if cliente else None
    emissao.natureza_operacao = dados.natureza_operacao.strip().upper()
    emissao.indicador_presenca = dados.indicador_presenca
    emissao.modalidade_frete = dados.modalidade_frete
    for campo, valor in pagamento.items():
        setattr(emissao, campo, valor)
    emissao.informacoes_complementares = (dados.informacoes_complementares or "").strip() or None
    for antigo in (await session.execute(
        select(ItemEmissaoNfe).where(ItemEmissaoNfe.emissao_nfe_id == emissao.id)
    )).scalars().all():
        await session.delete(antigo)
    await session.flush()
    ids_itens = sorted(uuid.uuid4() for _ in itens_resolvidos)
    for id_item, item in zip(ids_itens, itens_resolvidos):
        session.add(ItemEmissaoNfe(id=id_item, emissao_nfe_id=emissao.id, **item))
    _voltar_para_fila(emissao)
    await session.commit()
    await session.refresh(emissao)
    return (await _serializar(session, [emissao]))[0]


@router.post("/{emissao_id}/reenviar", response_model=EmissaoNfeOut)
async def reenviar_emissao_nfe(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> EmissaoNfeOut:
    """Recoloca na fila agora, sem esperar a proxima tentativa automatica
    (ex.: o cadastro foi corrigido -- o worker remonta com o cadastro atual)."""
    emissao = await _travar_rejeitada(session, emissao_id, contexto.empresa_id)
    _voltar_para_fila(emissao)
    await session.commit()
    await session.refresh(emissao)
    return (await _serializar(session, [emissao]))[0]
