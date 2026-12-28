import io
import logging
import uuid
import zipfile
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.spedy_client import SpedyClient
from app.adapters.stone_vendas import (
    CabecalhoInvalidoError,
    NotaCandidata,
    identificadores_possiveis,
    parsear_relatorio_stone,
)
from app.config import Settings, get_settings
from app.crypto import decifrar
from app.danfe import gerar_danfse_fallback
from app.db import get_db
from app.models import AmbienteEnum, Cliente, Emissao, Empresa, OrigemEmissao, ProvedorEmissao, StatusEmissao
from app.numeracao import reservar_proximo_numero
from app.pedidos_servico import criar_pedido_servico, garantir_numero
from app.periodo import FUSO_BRT, fim_do_dia_brt, inicio_do_dia_brt
from app.schemas import (
    CancelarEmissaoIn, EmissaoLoteOut, EmissaoManualIn, EmissaoOut, EmissoesIdsIn, ExclusaoLoteOut,
)
from app.security import ContextoAutenticado, exigir_admin_empresa, get_empresa_ativa
from nfse_core import SefinClient, ler_resposta_emissao

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/emissoes", tags=["emissoes"])


async def _exigir_nfse(session: AsyncSession, empresa_id) -> None:
    empresa = await session.get(Empresa, empresa_id)
    if not empresa.emite_nfse:
        raise HTTPException(
            status_code=422,
            detail="Esta empresa nao tem dados de NFS-e: preencha o codigo de tributacao e a descricao "
                   "do servico em Configuracoes > Tributacao",
        )


@router.post("/manual", response_model=EmissaoOut, status_code=201)
async def emitir_manual(
    dados: EmissaoManualIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Emissao:
    await _exigir_nfse(session, contexto.empresa_id)
    serie, numero = await reservar_proximo_numero(session, contexto.empresa_id)
    emissao = Emissao(
        empresa_id=contexto.empresa_id,
        origem=OrigemEmissao.manual,
        status=StatusEmissao.pendente,
        serie=serie,
        numero=numero,
        tomador_cpf_cnpj=dados.cpf_cnpj,
        tomador_nome=dados.nome,
        tomador_email=dados.email,
        descricao=dados.descricao,
        valor=dados.valor,
        competencia=dados.competencia,
        criada_por_usuario_id=contexto.usuario.id,
    )
    session.add(emissao)
    await session.commit()
    await session.refresh(emissao)
    return emissao


@router.get("", response_model=list[EmissaoOut])
async def listar_emissoes(
    status: StatusEmissao | None = Query(default=None),
    inicio: date | None = Query(default=None),
    fim: date | None = Query(default=None),
    vencimento_inicio: date | None = Query(default=None),
    vencimento_fim: date | None = Query(default=None),
    competencia_inicio: date | None = Query(default=None),
    competencia_fim: date | None = Query(default=None),
    produto: str | None = Query(default=None),
    tipo_produto: str | None = Query(default=None),
    bandeira: str | None = Query(default=None),
    codigo_autorizacao: str | None = Query(default=None),
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> list[Emissao]:
    stmt = select(Emissao).where(Emissao.empresa_id == contexto.empresa_id)
    if status is not None:
        stmt = stmt.where(Emissao.status == status)
    else:
        # Pedidos recusados ficam fora da lista padrao (so via ?status=recusado).
        stmt = stmt.where(Emissao.status != StatusEmissao.recusado)
    # Limites ancorados em BRT: `criada_em` e timestamptz e comparar com um
    # `date` cru deixaria o Postgres converter pelo TimeZone da sessao (UTC),
    # jogando as notas do fim da noite para o dia/mes seguinte. Ver app/periodo.py.
    if inicio is not None:
        stmt = stmt.where(Emissao.criada_em >= inicio_do_dia_brt(inicio))
    if fim is not None:
        stmt = stmt.where(Emissao.criada_em < fim_do_dia_brt(fim))
    # `data_vencimento` e Date puro (sem timezone), sem a mesma pegadinha.
    if vencimento_inicio is not None:
        stmt = stmt.where(Emissao.data_vencimento >= vencimento_inicio)
    if vencimento_fim is not None:
        stmt = stmt.where(Emissao.data_vencimento <= vencimento_fim)
    if competencia_inicio is not None:
        stmt = stmt.where(Emissao.competencia >= competencia_inicio)
    if competencia_fim is not None:
        stmt = stmt.where(Emissao.competencia <= competencia_fim)
    if produto is not None:
        stmt = stmt.where(Emissao.produto == produto)
    if tipo_produto is not None:
        stmt = stmt.where(Emissao.tipo_produto == tipo_produto)
    if bandeira is not None:
        stmt = stmt.where(Emissao.bandeira == bandeira)
    if codigo_autorizacao is not None:
        stmt = stmt.where(Emissao.codigo_autorizacao == codigo_autorizacao)
    stmt = stmt.order_by(Emissao.criada_em.desc())
    return list((await session.execute(stmt)).scalars().all())


async def _obter_xml(
    emissao: Emissao, empresa: Empresa, settings: Settings, session: AsyncSession,
) -> tuple[bytes, str] | None:
    # Autorizada: devolve o XML oficial da NFS-e. No provedor Spedy esse XML
    # nunca fica guardado no nosso banco — a Spedy assina do lado dela —
    # entao busca sob demanda em /service-invicoes/{id}/xml (mesmo padrao do
    # PDF). No provedor direto o worker ja grava o XML da SEFIN na emissao.
    if emissao.status == StatusEmissao.autorizada:
        nome_arquivo = f"NFSe_{emissao.serie}_{emissao.numero}.xml"
        if ProvedorEmissao(empresa.provedor_emissao) == ProvedorEmissao.spedy:
            api_key = decifrar(empresa.spedy_api_key_cifrada, settings.fernet_key)
            cliente_spedy = SpedyClient(AmbienteEnum(empresa.ambiente).value, api_key)
            try:
                xml = await cliente_spedy.baixar_xml(emissao.spedy_nota_id)
            except Exception:
                logger.warning(
                    "falha ao buscar o XML da NFS-e na Spedy para a emissao %s", emissao.id, exc_info=True,
                )
                return None
            finally:
                await cliente_spedy.close()
            return xml, nome_arquivo
        if emissao.xml_nfse:
            return emissao.xml_nfse, nome_arquivo
        # Nota ja autorizada (tem chave) mas o XML nao foi gravado no momento
        # da emissao -- confirmado ao vivo que a resposta de sucesso as vezes
        # chega sem o campo do XML (ou a descompressao falha). Busca ao vivo
        # por GET /nfse/{chave}, mesmo padrao de sob-demanda do PDF oficial
        # (fetch_danfse_pdf) -- e grava de volta pra nao precisar buscar de
        # novo da proxima vez.
        if not emissao.chave_acesso:
            return None
        try:
            pfx_base64 = decifrar(empresa.certificado_pfx_cifrado, settings.fernet_key)
            senha = (
                decifrar(empresa.certificado_senha_cifrada, settings.fernet_key)
                if empresa.certificado_senha_cifrada
                else None
            )
            cliente = SefinClient(AmbienteEnum(empresa.ambiente).value, pfx_base64, senha)
            try:
                bruta = await cliente.consultar_nfse(emissao.chave_acesso)
            finally:
                await cliente.close()
            xml = ler_resposta_emissao(bruta).xml_nfse
        except Exception:
            logger.warning(
                "falha ao buscar o XML ao vivo na SEFIN para a emissao %s", emissao.id, exc_info=True,
            )
            return None
        if not xml:
            return None
        emissao.xml_nfse = xml
        await session.commit()
        return xml, nome_arquivo
    # Rejeitada: nao existe NFS-e — devolve o XML da DPS que foi assinado e
    # submetido, util pra conferir o que exatamente foi enviado/recusado. So
    # existe no provedor direto (a Spedy nunca expoe a DPS pro cliente).
    if emissao.status == StatusEmissao.rejeitada and emissao.xml_dps:
        return emissao.xml_dps, f"DPS_{emissao.serie}_{emissao.numero}.xml"
    return None


@router.get("/{emissao_id}/xml")
async def baixar_xml(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    emissao = await session.get(Emissao, emissao_id)
    if emissao is None or emissao.empresa_id != contexto.empresa_id:
        raise HTTPException(status_code=404)

    empresa = await session.get(Empresa, emissao.empresa_id)
    resultado = await _obter_xml(emissao, empresa, settings, session)
    if resultado is None:
        raise HTTPException(status_code=404, detail="XML nao disponivel para esta emissao")
    conteudo, nome_arquivo = resultado

    return Response(
        content=conteudo, media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"'},
    )


@router.post("/download-xmls")
async def baixar_xmls_em_lote(
    dados: EmissoesIdsIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    stmt = select(Emissao).where(Emissao.id.in_(dados.ids), Emissao.empresa_id == contexto.empresa_id)
    emissoes = list((await session.execute(stmt)).scalars().all())

    buffer = io.BytesIO()
    adicionados = 0
    if emissoes:
        empresa = await session.get(Empresa, contexto.empresa_id)
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zip_arquivo:
            for emissao in emissoes:
                resultado = await _obter_xml(emissao, empresa, settings, session)
                if resultado is None:
                    continue
                conteudo, nome_arquivo = resultado
                zip_arquivo.writestr(nome_arquivo, conteudo)
                adicionados += 1

    if adicionados == 0:
        raise HTTPException(status_code=404, detail="Nenhum XML disponivel para os itens selecionados")

    return Response(
        content=buffer.getvalue(), media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="notas_xml.zip"'},
    )


@router.get("/{emissao_id}/resposta-bruta")
async def baixar_resposta_bruta(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Response:
    emissao = await session.get(Emissao, emissao_id)
    if emissao is None or emissao.empresa_id != contexto.empresa_id or not emissao.resposta_bruta:
        raise HTTPException(status_code=404, detail="Resposta bruta nao disponivel para esta emissao")

    return Response(
        content=emissao.resposta_bruta, media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="RESPOSTA_{emissao.serie}_{emissao.numero}.json"'
        },
    )


@router.get("/{emissao_id}/requisicao-bruta")
async def baixar_requisicao_bruta(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Response:
    emissao = await session.get(Emissao, emissao_id)
    if emissao is None or emissao.empresa_id != contexto.empresa_id or not emissao.requisicao_bruta:
        raise HTTPException(status_code=404, detail="Requisicao bruta nao disponivel para esta emissao")

    return Response(
        content=emissao.requisicao_bruta, media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="REQUISICAO_{emissao.serie}_{emissao.numero}.json"'
        },
    )


async def _gerar_pdf_bytes(emissao: Emissao, empresa: Empresa, settings: Settings) -> bytes:
    # AmbienteEnum(...) normaliza o valor recem-carregado do banco — ver
    # comentario equivalente no worker.py (Task 10) e o bug original na Task 5.
    #
    # `fetch_danfse_pdf` promete devolver None em vez de levantar quando o ADN
    # nao responde, mas antes disso ela chama load_pfx_pem, que levanta
    # CertificateError com certificado vencido/senha errada — e `decifrar`
    # levanta InvalidToken se a FERNET_KEY nao bater. O except e
    # deliberadamente amplo: QUALQUER falha em alcancar o PDF oficial deve cair
    # no fallback local, que nem precisa do certificado — a razao de existir do
    # fallback e o usuario sempre receber um PDF, nunca um 500
    # (ARMADILHAS.md item 10).
    try:
        if ProvedorEmissao(empresa.provedor_emissao) == ProvedorEmissao.spedy:
            api_key = decifrar(empresa.spedy_api_key_cifrada, settings.fernet_key)
            cliente_spedy = SpedyClient(AmbienteEnum(empresa.ambiente).value, api_key)
            try:
                pdf = await cliente_spedy.baixar_pdf(emissao.spedy_nota_id)
            finally:
                await cliente_spedy.close()
        else:
            pfx_base64 = decifrar(empresa.certificado_pfx_cifrado, settings.fernet_key)
            senha = (
                decifrar(empresa.certificado_senha_cifrada, settings.fernet_key)
                if empresa.certificado_senha_cifrada
                else None
            )
            pdf = await SefinClient.fetch_danfse_pdf(
                AmbienteEnum(empresa.ambiente).value, pfx_base64, senha, emissao.chave_acesso
            )
    except Exception:
        logger.warning(
            "falha ao buscar o DANFSe oficial da emissao %s; usando o fallback local",
            emissao.id, exc_info=True,
        )
        pdf = None
    if pdf is None:
        pdf = gerar_danfse_fallback(emissao, empresa)
    return pdf


@router.get("/{emissao_id}/pdf")
async def baixar_pdf(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    emissao = await session.get(Emissao, emissao_id)
    if emissao is None or emissao.empresa_id != contexto.empresa_id:
        raise HTTPException(status_code=404)
    if emissao.status != StatusEmissao.autorizada:
        raise HTTPException(status_code=404, detail="Nota nao autorizada")

    empresa = await session.get(Empresa, emissao.empresa_id)
    pdf = await _gerar_pdf_bytes(emissao, empresa, settings)
    return Response(content=pdf, media_type="application/pdf")


@router.post("/download-pdfs")
async def baixar_pdfs_em_lote(
    dados: EmissoesIdsIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    stmt = select(Emissao).where(
        Emissao.id.in_(dados.ids),
        Emissao.empresa_id == contexto.empresa_id,
        Emissao.status == StatusEmissao.autorizada,
    )
    emissoes = list((await session.execute(stmt)).scalars().all())

    buffer = io.BytesIO()
    adicionados = 0
    if emissoes:
        empresa = await session.get(Empresa, contexto.empresa_id)
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zip_arquivo:
            for emissao in emissoes:
                pdf = await _gerar_pdf_bytes(emissao, empresa, settings)
                zip_arquivo.writestr(f"NFSe_{emissao.serie}_{emissao.numero}.pdf", pdf)
                adicionados += 1

    if adicionados == 0:
        raise HTTPException(status_code=404, detail="Nenhum PDF disponivel para os itens selecionados")

    return Response(
        content=buffer.getvalue(), media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="notas_pdf.zip"'},
    )


async def _obter_ou_criar_cliente_padrao_csv(session: AsyncSession, empresa_id: uuid.UUID) -> Cliente:
    cliente = (
        await session.execute(
            select(Cliente).where(Cliente.empresa_id == empresa_id, Cliente.eh_padrao_csv.is_(True))
        )
    ).scalar_one_or_none()
    if cliente is None:
        cliente = Cliente(
            empresa_id=empresa_id, nome="Cliente nao identificado (importacao CSV)",
            eh_padrao_csv=True,
        )
        session.add(cliente)
        await session.flush()
    return cliente


async def _processar_csv(
    conteudo: bytes, contexto: ContextoAutenticado, session: AsyncSession, *, confirmar: bool,
) -> dict:
    try:
        resultado = parsear_relatorio_stone(conteudo)
    except CabecalhoInvalidoError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    ignoradas = dict(resultado.ignoradas)
    ignoradas["ja_emitida_anteriormente"] = 0

    stone_ids = sorted({
        identificador for nota in resultado.notas for identificador in identificadores_possiveis(nota)
    })
    existentes: set[str] = set()
    if stone_ids:
        linhas = await session.execute(
            select(Emissao.stone_charge_id).where(
                Emissao.empresa_id == contexto.empresa_id,
                Emissao.stone_charge_id.in_(stone_ids),
            )
        )
        existentes = {linha[0] for linha in linhas}

    notas_validas: list[NotaCandidata] = []
    for nota in resultado.notas:
        if existentes.intersection(identificadores_possiveis(nota)):
            ignoradas["ja_emitida_anteriormente"] += 1
            continue
        notas_validas.append(nota)

    if confirmar and notas_validas:
        await _exigir_nfse(session, contexto.empresa_id)
        empresa = await session.get(Empresa, contexto.empresa_id)
        cliente_padrao = await _obter_ou_criar_cliente_padrao_csv(session, contexto.empresa_id)
        for nota in notas_validas:
            await criar_pedido_servico(
                session, empresa,
                origem=OrigemEmissao.csv,
                cliente_id=cliente_padrao.id,
                stone_charge_id=nota.stone_charge_id,
                descricao=(
                    f"{empresa.descricao_servico_padrao} - "
                    f"Venda: {nota.data_vencimento:%d/%m/%Y}"
                ),
                valor=nota.valor,
                competencia=nota.data_vencimento.replace(day=1),
                data_vencimento=nota.data_vencimento,
                produto=nota.produto,
                tipo_produto=nota.tipo_produto,
                bandeira=nota.bandeira,
                codigo_autorizacao=nota.codigo_autorizacao,
                dh_emi_original=nota.data_ultimo_status.replace(tzinfo=FUSO_BRT),
                criada_por_usuario_id=contexto.usuario.id,
            )
        await session.commit()

    valor_total = sum((nota.valor for nota in notas_validas), Decimal("0"))
    return {
        "total_notas": len(notas_validas),
        "valor_total": str(valor_total.quantize(Decimal("0.01"))),
        "ignoradas": ignoradas,
    }


@router.post("/csv/preview")
async def preview_csv(
    arquivo: UploadFile = File(...),
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> dict:
    conteudo = await arquivo.read()
    return await _processar_csv(conteudo, contexto, session, confirmar=False)


@router.post("/csv/confirmar")
async def confirmar_csv(
    arquivo: UploadFile = File(...),
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> dict:
    conteudo = await arquivo.read()
    return await _processar_csv(conteudo, contexto, session, confirmar=True)


@router.post("/{emissao_id}/cancelar", response_model=EmissaoOut)
async def cancelar_emissao(
    emissao_id: uuid.UUID,
    dados: CancelarEmissaoIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> Emissao:
    emissao = await session.get(Emissao, emissao_id)
    if emissao is None or emissao.empresa_id != contexto.empresa_id:
        raise HTTPException(status_code=404)
    if emissao.status != StatusEmissao.autorizada:
        raise HTTPException(
            status_code=409, detail=f"So e possivel cancelar uma emissao autorizada (status atual: {emissao.status})"
        )
    emissao.status = StatusEmissao.cancelamento_pendente
    emissao.motivo_cancelamento = dados.motivo
    await session.commit()
    await session.refresh(emissao)
    return emissao


def _ambiente_da_emissao(emissao: Emissao, empresa: Empresa) -> AmbienteEnum:
    # emissao.ambiente e o ambiente de QUANDO essa nota foi de fato emitida
    # (ver app/worker.py) -- preferido sobre empresa.ambiente (atual), senao
    # uma empresa que troca de ambiente depois muda retroativamente o que
    # pode ser excluido pras notas antigas. So cai pro ambiente atual da
    # empresa em notas de antes desse campo existir (emissao.ambiente nulo).
    return AmbienteEnum(emissao.ambiente) if emissao.ambiente else AmbienteEnum(empresa.ambiente)


def _pode_excluir(emissao: Emissao, empresa: Empresa, eh_admin_plataforma: bool) -> bool:
    # Autorizada em homologacao: so nota de teste, sem efeito fiscal real --
    # qualquer admin da empresa pode excluir. Autorizada em PRODUCAO: e um
    # documento fiscal de verdade -- excluir aqui NAO cancela a nota na
    # prefeitura/Spedy (o registro continua existindo do lado de la, so sai
    # do nosso sistema); por isso, a pedido explicito do usuario (02/10),
    # restrito ao admin da PLATAFORMA (nao qualquer admin de empresa, que em
    # um sistema multiempresa poderia ser outro titular). Prefira /cancelar
    # sempre que possivel -- isto e pra quando cancelar nao e mais opcao.
    if emissao.status == StatusEmissao.autorizada:
        if _ambiente_da_emissao(emissao, empresa) == AmbienteEnum.homologacao:
            return True
        return eh_admin_plataforma
    return emissao.status in (
        StatusEmissao.pendente, StatusEmissao.rejeitada, StatusEmissao.aguardando_emissao,
    )


@router.delete("/{emissao_id}", status_code=204)
async def excluir_emissao(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> None:
    emissao = await session.get(Emissao, emissao_id)
    if emissao is None or emissao.empresa_id != contexto.empresa_id:
        raise HTTPException(status_code=404)

    empresa = await session.get(Empresa, emissao.empresa_id)
    if not _pode_excluir(emissao, empresa, contexto.eh_admin_plataforma):
        producao_autorizada = (
            emissao.status == StatusEmissao.autorizada
            and _ambiente_da_emissao(emissao, empresa) == AmbienteEnum.producao
        )
        detalhe = (
            "Nota autorizada em producao so pode ser excluida pelo admin da plataforma "
            "(use /cancelar para o fluxo normal)"
            if producao_autorizada
            else (
                "So e possivel excluir emissao aguardando emissao, pendente, rejeitada, ou "
                f"autorizada em homologacao (status atual: {emissao.status})"
            )
        )
        raise HTTPException(status_code=409, detail=detalhe)
    await session.delete(emissao)
    await session.commit()


@router.post("/excluir-lote", response_model=ExclusaoLoteOut)
async def excluir_emissoes_em_lote(
    dados: EmissoesIdsIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> ExclusaoLoteOut:
    stmt = select(Emissao).where(Emissao.id.in_(dados.ids), Emissao.empresa_id == contexto.empresa_id)
    emissoes = list((await session.execute(stmt)).scalars().all())
    empresa = await session.get(Empresa, contexto.empresa_id)

    excluidas = 0
    for emissao in emissoes:
        if not _pode_excluir(emissao, empresa, contexto.eh_admin_plataforma):
            continue
        await session.delete(emissao)
        excluidas += 1
    await session.commit()
    return ExclusaoLoteOut(excluidas=excluidas, puladas=len(dados.ids) - excluidas)


@router.post("/{emissao_id}/emitir", response_model=EmissaoOut)
async def emitir_emissao(
    emissao_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Emissao:
    # Trava a linha (emissoes primeiro, depois a linha de numeracao em `empresas`,
    # mesma ordem de pedidos_servico._travar) e rel� o estado: sem isso, um
    # /recusar ou /aprovar concorrente seria sobrescrito ou reservaria 2 numeros.
    emissao = await session.get(Emissao, emissao_id, with_for_update=True, populate_existing=True)
    if emissao is None or emissao.empresa_id != contexto.empresa_id:
        raise HTTPException(status_code=404)
    if emissao.status not in (StatusEmissao.aguardando_emissao, StatusEmissao.rejeitada):
        raise HTTPException(
            status_code=409,
            detail=(
                "So e possivel emitir/reemitir nota aguardando emissao ou rejeitada "
                f"(status atual: {emissao.status})"
            ),
        )
    # So muda o status pra "pendente" -- o worker (loop_worker) e quem de
    # fato processa, do mesmo jeito que ja faz pra emissao manual/webhook.
    # Evita duplicar a logica de emissao aqui e mantem o request rapido (nao
    # bloqueia esperando a SEFIN/Spedy responder). Limpa o erro da tentativa
    # anterior na hora -- senao ele fica preso na tela ate o worker terminar
    # de reprocessar, parecendo que a nota ainda esta com problema.
    await garantir_numero(session, emissao)
    emissao.status = StatusEmissao.pendente
    emissao.erros = None
    # Reemissao manual sempre reinicia o contador de tentativas automaticas
    # (ver app/worker.py) -- nao faz sentido um clique manual "gastar" uma
    # das 3 tentativas automaticas, nem deixar uma tentativa automatica
    # agendada de uma rejeicao anterior disparar por cima disto.
    emissao.tentativas_reemissao = 0
    emissao.proxima_tentativa_em = None
    await session.commit()
    await session.refresh(emissao)
    return emissao


@router.post("/emitir-lote", response_model=EmissaoLoteOut)
async def emitir_emissoes_em_lote(
    dados: EmissoesIdsIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> EmissaoLoteOut:
    # Mesma ordem de lock de pedidos_servico._travar: emissoes por id, depois `empresas`.
    stmt = (
        select(Emissao)
        .where(Emissao.id.in_(dados.ids), Emissao.empresa_id == contexto.empresa_id)
        .order_by(Emissao.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    emissoes = list((await session.execute(stmt)).scalars().all())

    emitidas = 0
    for emissao in emissoes:
        if emissao.status not in (StatusEmissao.aguardando_emissao, StatusEmissao.rejeitada):
            continue
        await garantir_numero(session, emissao)
        emissao.status = StatusEmissao.pendente
        emissao.erros = None
        emissao.tentativas_reemissao = 0
        emissao.proxima_tentativa_em = None
        emitidas += 1
    await session.commit()
    return EmissaoLoteOut(emitidas=emitidas, puladas=len(dados.ids) - emitidas)
