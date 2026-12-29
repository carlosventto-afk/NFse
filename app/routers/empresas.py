import base64
import logging
import re
import uuid
from datetime import datetime, time, timezone
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.crypto import cifrar, decifrar
from app.adapters.spedy_provisionamento import chave_mestre_spedy, montar_dados_regime_tributario, provisionar_empresa
from app.adapters.spedy_client import SpedyClient, SpedyError
from app.db import get_db
from app.models import AmbienteEnum, Emissao, EmissaoNfe, Empresa, PapelUsuario, Usuario, UsuarioEmpresa
from app.municipios import municipio
from app.schemas import (
    EmpresaAtivaOut, EmpresaDetalheOut, EmpresaResumoOut, NfstockHistoricoIn, NfstockIn, NfstockOut, NumeracaoIn, NumeracaoNfeIn, NumeracaoNfeOut, NumeracaoOut,
    VincularUsuarioIn, normalizar_cep,
)
from app.security import (
    ContextoAutenticado, exigir_admin_empresa, exigir_admin_plataforma, get_contexto_autenticado,
    get_empresa_ativa,
)
from nfse_core import CertificateError, conferir_titularidade, inspecionar
from scripts.criar_empresa import criar_empresa

router = APIRouter(prefix="/empresas", tags=["empresas"])
logger = logging.getLogger(__name__)


@router.post("", status_code=201)
async def criar_empresa_via_api(
    cnpj: str = Form(...),
    inscricao_municipal: str | None = Form(None),
    municipio_ibge: str = Form(...),
    local_prestacao_ibge: str | None = Form(None),
    op_simp_nac: int = Form(...),
    regime_apuracao_sn: str | None = Form(None),
    codigo_tributacao: str | None = Form(None),
    codigo_tributacao_municipal: str | None = Form(None),
    cnae: str | None = Form(None),
    descricao_servico_padrao: str | None = Form(None),
    ambiente: str = Form(...),
    senha_certificado: str = Form(...),
    titular_email: str = Form(...),
    pfx: UploadFile = File(...),
    contexto: ContextoAutenticado = Depends(get_contexto_autenticado),
    session: AsyncSession = Depends(get_db),
) -> dict:
    if not contexto.eh_admin_plataforma and titular_email != contexto.usuario.email:
        raise HTTPException(status_code=403, detail="So e possivel criar empresa para si mesmo")

    cnpj = "".join(filter(str.isdigit, cnpj))
    if len(cnpj) != 14:
        raise HTTPException(status_code=422, detail="CNPJ deve ter 14 digitos")
    inscricao_municipal = (inscricao_municipal or "").strip() or None
    local_prestacao_ibge = (local_prestacao_ibge or "").strip() or None
    codigo_tributacao_municipal = (codigo_tributacao_municipal or "").strip() or None
    cnae = (cnae or "").strip() or None
    regime_apuracao_sn_int = int(regime_apuracao_sn) if (regime_apuracao_sn or "").strip() else None
    codigo_tributacao, descricao_servico_padrao = _dados_nfse(codigo_tributacao, descricao_servico_padrao)

    pfx_bytes = await pfx.read()
    pfx_base64 = base64.b64encode(pfx_bytes).decode()

    try:
        empresa = await criar_empresa(
            session,
            cnpj=cnpj,
            inscricao_municipal=inscricao_municipal,
            municipio_ibge=municipio_ibge,
            local_prestacao_ibge=local_prestacao_ibge,
            op_simp_nac=op_simp_nac,
            regime_apuracao_sn=regime_apuracao_sn_int,
            codigo_tributacao=codigo_tributacao,
            codigo_tributacao_municipal=codigo_tributacao_municipal,
            cnae=cnae,
            descricao_servico_padrao=descricao_servico_padrao,
            ambiente=ambiente,
            pfx_base64=pfx_base64,
            senha_certificado=senha_certificado,
            webhook_token=base64.urlsafe_b64encode(cnpj.encode()).decode(),
            titular_email=titular_email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    return {
        "id": str(empresa.id), "cnpj": empresa.cnpj,
        "ambiente": empresa.ambiente if isinstance(empresa.ambiente, str) else empresa.ambiente.value,
    }


@router.get("", response_model=list[EmpresaResumoOut])
async def listar_todas_as_empresas(
    contexto: ContextoAutenticado = Depends(exigir_admin_plataforma),
    session: AsyncSession = Depends(get_db),
) -> list[Empresa]:
    stmt = select(Empresa).order_by(Empresa.cnpj)
    return list((await session.execute(stmt)).scalars().all())


@router.post("/{empresa_id}/vincular-usuario", status_code=204)
async def vincular_usuario_a_empresa(
    empresa_id: uuid.UUID,
    dados: VincularUsuarioIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_plataforma),
    session: AsyncSession = Depends(get_db),
) -> None:
    empresa = await session.get(Empresa, empresa_id)
    if empresa is None:
        raise HTTPException(status_code=404, detail="Empresa nao encontrada")

    usuario = (
        await session.execute(select(Usuario).where(Usuario.email == dados.email))
    ).scalar_one_or_none()
    if usuario is None:
        raise HTTPException(status_code=404, detail="Nenhum usuario com esse e-mail")

    vinculo_existente = (
        await session.execute(
            select(UsuarioEmpresa).where(
                UsuarioEmpresa.usuario_id == usuario.id, UsuarioEmpresa.empresa_id == empresa_id,
            )
        )
    ).scalar_one_or_none()
    if vinculo_existente is not None:
        raise HTTPException(status_code=409, detail="Usuario ja tem acesso a essa empresa")

    session.add(
        UsuarioEmpresa(usuario_id=usuario.id, empresa_id=empresa_id, papel=PapelUsuario(dados.papel))
    )
    await session.commit()


@router.get("/ativa", response_model=EmpresaAtivaOut)
async def obter_empresa_ativa(
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Empresa:
    # Qualquer membro (operador incluido): a barra superior mostra razao
    # social e ambiente pra ninguem emitir em producao achando que testa.
    return await session.get(Empresa, contexto.empresa_id)


@router.get("/mim", response_model=EmpresaDetalheOut)
async def obter_minha_empresa(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> Empresa:
    return await session.get(Empresa, contexto.empresa_id)


_CSC_FORMATO = re.compile(r"^[A-Za-z0-9-]{16,36}$")


def _validar_csc(id_csc: str | None, csc: str | None) -> tuple[str, str] | None:
    """(id com 6 digitos, CSC) para gravar, ou None quando o CSC nao veio (mantem o atual).

    O CSC tem de 16 a 36 caracteres (letras, numeros e hifen) e e gerado no
    portal da SEFAZ junto com o identificador (ex.: 000001)."""
    csc = (csc or "").strip()
    id_csc = (id_csc or "").strip()
    if not csc:
        return None
    if not id_csc.isdigit() or len(id_csc) > 6:
        raise HTTPException(status_code=422, detail="nfce_id_csc deve ter ate 6 digitos (ex.: 000001)")
    if not _CSC_FORMATO.match(csc):
        raise HTTPException(
            status_code=422,
            detail="nfce_csc deve ter de 16 a 36 caracteres (letras, numeros e hifen), como gerado na SEFAZ",
        )
    return id_csc.zfill(6), csc


def _dados_nfse(codigo_tributacao: str | None, descricao: str | None) -> tuple[str, str]:
    """(código de tributação, descrição do serviço) da NFS-e. Os dois vazios = a
    empresa não emite NFS-e (só NF-e/NFC-e); o código sem descrição é recusado,
    porque a nota de serviço sairia sem o texto do serviço."""
    codigo = (codigo_tributacao or "").strip()
    texto = (descricao or "").strip()
    if codigo and not texto:
        raise HTTPException(
            status_code=422,
            detail="Informe a descricao do servico para emitir NFS-e (ou deixe o codigo de tributacao vazio)",
        )
    return codigo, texto


def _decimal_opcional(valor: str, campo: str, maximo: Decimal) -> Decimal | None:
    """Campo numerico de formulario: vazio limpa; aceita virgula decimal."""
    texto = valor.strip().replace(",", ".")
    if not texto:
        return None
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        raise HTTPException(status_code=422, detail=f"{campo} deve ser um numero (ex.: 2.56)")
    if not Decimal("0") <= numero <= maximo:
        raise HTTPException(status_code=422, detail=f"{campo} deve estar entre 0 e {maximo}")
    return numero


@router.put("/mim", response_model=EmpresaDetalheOut)
async def editar_minha_empresa(
    cnpj: str = Form(...),
    inscricao_municipal: str | None = Form(None),
    municipio_ibge: str = Form(...),
    local_prestacao_ibge: str | None = Form(None),
    op_simp_nac: int = Form(...),
    regime_apuracao_sn: str | None = Form(None),
    codigo_tributacao: str | None = Form(None),
    codigo_tributacao_municipal: str | None = Form(None),
    cnae: str | None = Form(None),
    nbs_code: str | None = Form(None),
    aliquota_iss: str | None = Form(None),
    ibs_cbs_cst: str | None = Form(None),
    ibs_cbs_classificacao: str | None = Form(None),
    ibs_cbs_codigo_indicador_operacao: str | None = Form(None),
    descricao_servico_padrao: str | None = Form(None),
    # "false" = a empresa não emite NFS-e (só NF-e/NFC-e): limpa os dados de serviço.
    emite_nfse: str | None = Form(None),
    ambiente: str = Form(...),
    # Ambiente da NF-e e da NFC-e; nao enviados = mantem os atuais.
    ambiente_nfe: str | None = Form(None),
    ambiente_nfce: str | None = Form(None),
    senha_certificado: str | None = Form(None),
    pfx: UploadFile | None = File(None),
    razao_social: str | None = Form(None),
    logradouro: str | None = Form(None),
    numero: str | None = Form(None),
    complemento: str | None = Form(None),
    bairro: str | None = Form(None),
    cep: str | None = Form(None),
    provedor_emissao: str | None = Form(None),
    forcar_reprovisionamento_spedy: str | None = Form(None),
    uf: str | None = Form(None),
    crt: int | None = Form(None),
    inscricao_estadual: str | None = Form(None),
    nome_fantasia: str | None = Form(None),
    telefone: str | None = Form(None),
    aliquota_credito_sn: str | None = Form(None),
    nfce_id_csc: str | None = Form(None),
    nfce_csc: str | None = Form(None),
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> Empresa:
    cnpj = "".join(filter(str.isdigit, cnpj))
    if len(cnpj) != 14:
        raise HTTPException(status_code=422, detail="CNPJ deve ter 14 digitos")
    if ambiente not in ("homologacao", "producao"):
        raise HTTPException(status_code=422, detail="Ambiente deve ser homologacao ou producao")
    for nome, valor in (("NF-e", ambiente_nfe), ("NFC-e", ambiente_nfce)):
        if valor is not None and valor not in ("homologacao", "producao"):
            raise HTTPException(status_code=422, detail=f"Ambiente da {nome} deve ser homologacao ou producao")
    if provedor_emissao is not None and provedor_emissao not in ("direto", "spedy", "nacional"):
        raise HTTPException(status_code=422, detail="provedor_emissao deve ser direto, spedy ou nacional")
    inscricao_municipal = (inscricao_municipal or "").strip() or None
    local_prestacao_ibge = (local_prestacao_ibge or "").strip() or None
    codigo_tributacao_municipal = (codigo_tributacao_municipal or "").strip() or None
    cnae = (cnae or "").strip() or None
    nbs_code = (nbs_code or "").strip() or None
    uf_normalizada = (uf or "").strip().upper() or None
    if uf_normalizada is not None and not (
        len(uf_normalizada) == 2 and uf_normalizada.isascii() and uf_normalizada.isalpha()
    ):
        raise HTTPException(status_code=422, detail="uf deve ter exatamente 2 letras (ex.: PA)")
    regime_apuracao_sn_int = int(regime_apuracao_sn) if (regime_apuracao_sn or "").strip() else None
    aliquota_iss_decimal = None
    if (aliquota_iss or "").strip():
        try:
            aliquota_iss_decimal = Decimal(aliquota_iss.strip().replace(",", "."))
        except InvalidOperation:
            raise HTTPException(status_code=422, detail="aliquota_iss deve ser um numero (ex.: 2 ou 2.5)")
    ibs_cbs_cst_int = None
    if (ibs_cbs_cst or "").strip():
        try:
            ibs_cbs_cst_int = int(ibs_cbs_cst.strip())
        except ValueError:
            raise HTTPException(status_code=422, detail="ibs_cbs_cst deve ser um numero inteiro")
    ibs_cbs_classificacao_int = None
    if (ibs_cbs_classificacao or "").strip():
        try:
            ibs_cbs_classificacao_int = int(ibs_cbs_classificacao.strip())
        except ValueError:
            raise HTTPException(status_code=422, detail="ibs_cbs_classificacao deve ser um numero inteiro")
    ibs_cbs_codigo_indicador_operacao = (ibs_cbs_codigo_indicador_operacao or "").strip() or None
    forcar_reprovisionamento = (forcar_reprovisionamento_spedy or "").strip().lower() in ("true", "on", "1")

    csc_novo = _validar_csc(nfce_id_csc, nfce_csc)

    empresa = await session.get(Empresa, contexto.empresa_id)

    # Calculado ANTES do bloco de troca de certificado de proposito: precisa
    # comparar `ambiente` (form) contra o `empresa.ambiente` ainda intacto
    # (valor do banco), e bloquear a troca de certificado antes que qualquer
    # mutacao seja aplicada -- senao o certificado seria trocado localmente
    # mesmo com a resposta 422, deixando local/Spedy inconsistentes.
    provedor_emissao_final = provedor_emissao if provedor_emissao is not None else empresa.provedor_emissao
    ja_provisionada_spedy = provedor_emissao_final == "spedy" and empresa.spedy_empresa_id is not None
    ambiente_mudou = ambiente != empresa.ambiente
    if ja_provisionada_spedy and pfx is not None:
        raise HTTPException(
            status_code=422,
            detail=(
                "esta empresa ja esta provisionada na Spedy -- trocar o certificado exige "
                "reconfigurar o provedor manualmente (ainda nao suportado automaticamente); "
                "contate o suporte"
            ),
        )

    if pfx is not None:
        if not senha_certificado:
            raise HTTPException(status_code=422, detail="senha_certificado e obrigatoria ao trocar o certificado")
        pfx_bytes = await pfx.read()
        pfx_base64 = base64.b64encode(pfx_bytes).decode()
        try:
            info = inspecionar(pfx_base64, senha_certificado)
        except CertificateError as exc:
            raise HTTPException(status_code=422, detail=f"Certificado invalido: {exc}")
        aviso_titularidade = conferir_titularidade(info, cnpj)
        if aviso_titularidade:
            raise HTTPException(status_code=422, detail=aviso_titularidade)
        if info.expirado:
            raise HTTPException(
                status_code=422, detail=f"Certificado ja esta vencido em {info.valido_ate:%d/%m/%Y}"
            )
        fernet_key = get_settings().fernet_key
        empresa.certificado_pfx_cifrado = cifrar(pfx_base64, fernet_key)
        empresa.certificado_senha_cifrada = cifrar(senha_certificado, fernet_key)
        empresa.certificado_valido_ate = info.valido_ate

    empresa.cnpj = cnpj
    empresa.inscricao_municipal = inscricao_municipal
    empresa.municipio_ibge = municipio_ibge
    empresa.local_prestacao_ibge = local_prestacao_ibge
    empresa.op_simp_nac = op_simp_nac
    empresa.regime_apuracao_sn = regime_apuracao_sn_int
    # Campo não enviado (None) mantém o atual; emite_nfse=false desliga a NFS-e.
    if (emite_nfse or "").strip().lower() == "false":
        empresa.codigo_tributacao, empresa.descricao_servico_padrao = "", ""
    elif codigo_tributacao is not None or descricao_servico_padrao is not None:
        empresa.codigo_tributacao, empresa.descricao_servico_padrao = _dados_nfse(
            codigo_tributacao if codigo_tributacao is not None else empresa.codigo_tributacao,
            descricao_servico_padrao if descricao_servico_padrao is not None else empresa.descricao_servico_padrao,
        )
    empresa.codigo_tributacao_municipal = codigo_tributacao_municipal
    empresa.cnae = cnae
    empresa.nbs_code = nbs_code
    empresa.aliquota_iss = aliquota_iss_decimal
    empresa.ibs_cbs_cst = ibs_cbs_cst_int
    empresa.ibs_cbs_classificacao = ibs_cbs_classificacao_int
    empresa.ibs_cbs_codigo_indicador_operacao = ibs_cbs_codigo_indicador_operacao
    empresa.ambiente = ambiente
    if ambiente_nfe is not None:
        empresa.ambiente_nfe = ambiente_nfe
    if ambiente_nfce is not None:
        empresa.ambiente_nfce = ambiente_nfce

    # None = campo nao enviado nesse request (cliente antigo que nao conhece
    # esses campos) -- mantem o valor atual. String vazia enviada de proposito
    # ainda limpa o campo (mesmo comportamento de antes pra quem manda "").
    if razao_social is not None:
        empresa.razao_social = razao_social.strip() or None
    if logradouro is not None:
        empresa.logradouro = logradouro.strip() or None
    if numero is not None:
        empresa.numero = numero.strip() or None
    if complemento is not None:
        empresa.complemento = complemento.strip() or None
    if bairro is not None:
        empresa.bairro = bairro.strip() or None
    if cep is not None:
        try:
            empresa.cep = normalizar_cep(cep)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    # Dados fiscais da NF-e: mesma regra (a tela atual de "Editar empresa"
    # ainda nao conhece esses campos -- salvar por ela nao pode apaga-los).
    if uf is not None:
        empresa.uf = uf_normalizada
    # Sem UF (empresa criada pela tela de cadastro, que so manda o municipio):
    # usa a do municipio -- sem ela a NF-e/NFC-e nao sai.
    if not empresa.uf:
        achado = municipio(empresa.municipio_ibge)
        if achado is not None:
            empresa.uf = achado[1]
    if crt is not None:
        empresa.crt = crt
    if inscricao_estadual is not None:
        empresa.inscricao_estadual = inscricao_estadual.strip() or None
    if nome_fantasia is not None:
        empresa.nome_fantasia = nome_fantasia.strip()[:60] or None
    if telefone is not None:
        empresa.telefone = "".join(filter(str.isdigit, telefone))[:14] or None
    if aliquota_credito_sn is not None:
        empresa.aliquota_credito_sn = _decimal_opcional(aliquota_credito_sn, "aliquota_credito_sn", maximo=Decimal("100"))
    if csc_novo is not None:
        empresa.nfce_id_csc, csc = csc_novo
        empresa.nfce_csc_cifrado = cifrar(csc, get_settings().fernet_key)

    # Reprovisiona do zero quando o ambiente muda numa empresa ja provisionada
    # na Spedy: homologacao e producao sao contas/chaves mestras separadas la
    # (ver _chave_mestre em spedy_provisionamento.py), entao so trocar o
    # campo local deixaria o spedy_empresa_id/api_key antigos apontando pra
    # conta errada. `empresa.ambiente` ja foi sobrescrito ha pouco (linha
    # acima), entao provisionar_empresa abaixo ja usa a chave mestra do
    # ambiente NOVO.
    #
    # forcar_reprovisionamento_spedy: acionado manualmente pelo admin
    # (checkbox em "Editar empresa") -- confirmado ao vivo (30/09) que a
    # chave de uma empresa ja provisionada pode ficar invalida do lado da
    # Spedy ("Usuario nao autenticado" na emissao, mesmo com a chave
    # decifrando certo aqui) sem nenhuma mudanca do nosso lado. Reaproveita
    # o certificado ja salvo (nao pede reenvio de .pfx); provisionar_empresa
    # ja trata o caso de CNPJ duplicado (apaga a empresa orfa na Spedy e
    # recria), entao forcar aqui sempre termina com uma empresa/chave nova
    # e valida la, seja qual for o estado anterior.
    precisa_provisionar = provedor_emissao_final == "spedy" and (
        empresa.spedy_empresa_id is None
        or (ja_provisionada_spedy and ambiente_mudou)
        or (ja_provisionada_spedy and forcar_reprovisionamento)
    )
    empresa.provedor_emissao = provedor_emissao_final

    if precisa_provisionar:
        fernet_key = get_settings().fernet_key
        pfx_base64 = decifrar(empresa.certificado_pfx_cifrado, fernet_key)
        senha_cert = (
            decifrar(empresa.certificado_senha_cifrada, fernet_key)
            if empresa.certificado_senha_cifrada else None
        )
        try:
            spedy_empresa_id, spedy_api_key = await provisionar_empresa(
                empresa, pfx_base64, senha_cert, get_settings(),
            )
        except SpedyError as exc:
            # Logado explicitamente: o proxy de producao (Easypanel) troca o
            # corpo de respostas 5xx por uma pagina generica, entao o detail
            # do HTTPException abaixo nunca chega ao navegador -- sem isto,
            # a causa real do erro (mensagem exata da Spedy) fica invisivel.
            # Inclui o corpo bruto da resposta (exc.body) alem da mensagem ja
            # interpretada -- a doc publica da Spedy ja divergiu do formato
            # real da API mais de uma vez, entao ter o corpo cru no log evita
            # ficar as cegas se isso acontecer de novo.
            logger.warning(
                "falha ao provisionar empresa %s na Spedy: %s | corpo bruto: %s",
                empresa.id, exc, exc.body, exc_info=True,
            )
            raise HTTPException(status_code=502, detail=str(exc))
        empresa.spedy_empresa_id = spedy_empresa_id
        empresa.spedy_api_key_cifrada = cifrar(spedy_api_key, fernet_key)
    elif provedor_emissao_final == "spedy" and empresa.spedy_empresa_id:
        # Empresa ja provisionada, sem reprovisionar agora: taxRegime/
        # specialTaxRegime e taxReformFieldsEnabled sao campos do CADASTRO
        # da empresa na Spedy (nao da nota) -- sincroniza a cada edicao pra
        # nao deixar o cadastro la desatualizado indefinidamente (ver caso
        # Belem, erro E188). Confirmado ao vivo (28/09): alterar_empresa
        # (PUT /companies/{id}) tambem so aceita a chave MESTRE -- usar a
        # chave da propria empresa aqui (como o codigo fazia antes) da
        # "Usuario nao autenticado". Mesmo padrao ja confirmado (16/09) pra
        # adicionar_certificado/configurar_nfse/habilitar_reforma_tributaria:
        # a chave da empresa so serve pras operacoes de emissao/consulta/
        # cancelamento (ver app/worker.py), nunca pra cadastro.
        #
        # Best-effort de proposito (nunca levanta HTTPException aqui):
        # confirmado ao vivo (28/09) que uma falha nesta sincronizacao
        # bloqueava o salvamento inteiro da empresa -- inclusive a troca de
        # provedor, que nao tem nada a ver com isto -- porque a excecao
        # interrompia a funcao antes do session.commit() mais abaixo. Se
        # falhar, so loga; tenta de novo na proxima edicao (idempotente).
        try:
            cliente_mestre = SpedyClient(
                AmbienteEnum(empresa.ambiente).value, chave_mestre_spedy(empresa.ambiente, get_settings()),
            )
            try:
                await cliente_mestre.alterar_empresa(
                    empresa.spedy_empresa_id, montar_dados_regime_tributario(empresa),
                )
                await cliente_mestre.habilitar_reforma_tributaria(empresa.spedy_empresa_id)
            finally:
                await cliente_mestre.close()
        except SpedyError as exc:
            logger.warning(
                "falha ao sincronizar cadastro da empresa %s na Spedy: %s | corpo bruto: %s",
                empresa.id, exc, getattr(exc, "body", None), exc_info=True,
            )

    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=422, detail="Ja existe uma empresa cadastrada com esse CNPJ")
    await session.refresh(empresa)
    return empresa


@router.get("/numeracao", response_model=NumeracaoOut)
async def obter_numeracao(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> Empresa:
    empresa = await session.get(Empresa, contexto.empresa_id)
    return empresa


@router.put("/numeracao", response_model=NumeracaoOut)
async def definir_numeracao(
    dados: NumeracaoIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> Empresa:
    maior_numero_usado = (
        await session.execute(
            select(func.max(Emissao.numero)).where(
                Emissao.empresa_id == contexto.empresa_id, Emissao.serie == dados.serie,
            )
        )
    ).scalar_one_or_none()
    if maior_numero_usado is not None and dados.proximo_numero <= maior_numero_usado:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Ja existe emissao com numero {maior_numero_usado} na serie {dados.serie}; "
                f"o proximo numero precisa ser maior que isso"
            ),
        )

    empresa = await session.get(Empresa, contexto.empresa_id)
    empresa.serie = dados.serie
    empresa.proximo_numero = dados.proximo_numero
    await session.commit()
    await session.refresh(empresa)
    return empresa


@router.get("/numeracao-nfe", response_model=NumeracaoNfeOut)
async def obter_numeracao_nfe(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NumeracaoNfeOut:
    empresa = await session.get(Empresa, contexto.empresa_id)
    return NumeracaoNfeOut(serie=empresa.serie_nfe, proximo_numero=empresa.proximo_numero_nfe)


@router.put("/numeracao-nfe", response_model=NumeracaoNfeOut)
async def definir_numeracao_nfe(
    dados: NumeracaoNfeIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NumeracaoNfeOut:
    """Espelha definir_numeracao, na sequencia PROPRIA da NF-e
    (Empresa.serie_nfe/proximo_numero_nfe, validada contra EmissaoNfe)."""
    maior_numero_usado = (
        await session.execute(
            select(func.max(EmissaoNfe.numero)).where(
                EmissaoNfe.empresa_id == contexto.empresa_id, EmissaoNfe.serie == dados.serie,
                EmissaoNfe.modelo == 55,
            )
        )
    ).scalar_one_or_none()
    if maior_numero_usado is not None and dados.proximo_numero <= maior_numero_usado:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Ja existe NF-e com numero {maior_numero_usado} na serie {dados.serie}; "
                f"o proximo numero precisa ser maior que isso"
            ),
        )

    empresa = await session.get(Empresa, contexto.empresa_id)
    empresa.serie_nfe = dados.serie
    empresa.proximo_numero_nfe = dados.proximo_numero
    await session.commit()
    await session.refresh(empresa)
    return NumeracaoNfeOut(serie=empresa.serie_nfe, proximo_numero=empresa.proximo_numero_nfe)


@router.get("/numeracao-nfce", response_model=NumeracaoNfeOut)
async def obter_numeracao_nfce(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NumeracaoNfeOut:
    empresa = await session.get(Empresa, contexto.empresa_id)
    return NumeracaoNfeOut(serie=empresa.serie_nfce, proximo_numero=empresa.proximo_numero_nfce)


@router.put("/numeracao-nfce", response_model=NumeracaoNfeOut)
async def definir_numeracao_nfce(
    dados: NumeracaoNfeIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NumeracaoNfeOut:
    """Sequencia PROPRIA da NFC-e (Empresa.serie_nfce/proximo_numero_nfce),
    validada so contra as NFC-e ja emitidas (modelo 65)."""
    maior_numero_usado = (
        await session.execute(
            select(func.max(EmissaoNfe.numero)).where(
                EmissaoNfe.empresa_id == contexto.empresa_id, EmissaoNfe.serie == dados.serie,
                EmissaoNfe.modelo == 65,
            )
        )
    ).scalar_one_or_none()
    if maior_numero_usado is not None and dados.proximo_numero <= maior_numero_usado:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Ja existe NFC-e com numero {maior_numero_usado} na serie {dados.serie}; "
                f"o proximo numero precisa ser maior que isso"
            ),
        )

    empresa = await session.get(Empresa, contexto.empresa_id)
    empresa.serie_nfce = dados.serie
    empresa.proximo_numero_nfce = dados.proximo_numero
    await session.commit()
    await session.refresh(empresa)
    return NumeracaoNfeOut(serie=empresa.serie_nfce, proximo_numero=empresa.proximo_numero_nfce)


async def _situacao_nfstock(session: AsyncSession, empresa: Empresa) -> NfstockOut:
    if not empresa.nfstock_token_cifrado:
        return NfstockOut(configurado=False)
    contagem = {"pendentes": 0, "enviadas": 0, "confirmadas": 0, "com_erro": 0}
    chaves = {None: "pendentes", "enviado": "enviadas", "confirmado": "confirmadas", "erro": "com_erro"}
    for modelo, criacao in ((Emissao, Emissao.criada_em), (EmissaoNfe, EmissaoNfe.criado_em)):
        linhas = await session.execute(
            select(modelo.nfstock_status, func.count()).where(
                modelo.empresa_id == empresa.id, modelo.status == "autorizada", criacao >= empresa.nfstock_ativo_desde,
            ).group_by(modelo.nfstock_status)
        )
        for situacao, total in linhas:
            contagem[chaves[situacao]] += total
    return NfstockOut(configurado=True, ativo_desde=empresa.nfstock_ativo_desde, **contagem)


@router.get("/nfstock", response_model=NfstockOut)
async def obter_nfstock(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NfstockOut:
    return await _situacao_nfstock(session, await session.get(Empresa, contexto.empresa_id))


@router.put("/nfstock", response_model=NfstockOut)
async def configurar_nfstock(
    dados: NfstockIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NfstockOut:
    """Liga o envio ao NFstock. Vale para notas criadas daqui em diante; trocar
    so o token (ja ligado) preserva a data de inicio."""
    empresa = await session.get(Empresa, contexto.empresa_id)
    empresa.nfstock_token_cifrado = cifrar(dados.token.strip(), get_settings().fernet_key)
    empresa.nfstock_ativo_desde = empresa.nfstock_ativo_desde or datetime.now(timezone.utc)
    await session.commit()
    return await _situacao_nfstock(session, empresa)


@router.delete("/nfstock", response_model=NfstockOut)
async def desligar_nfstock(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NfstockOut:
    empresa = await session.get(Empresa, contexto.empresa_id)
    empresa.nfstock_token_cifrado = None
    empresa.nfstock_ativo_desde = None
    await session.commit()
    return NfstockOut(configurado=False)


@router.post("/nfstock/reenviar", response_model=NfstockOut)
async def reenviar_nfstock_com_erro(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NfstockOut:
    """Recoloca na fila as notas que o NFstock recusou ou que esgotaram as tentativas."""
    for modelo in (Emissao, EmissaoNfe):
        await session.execute(
            update(modelo).where(modelo.empresa_id == contexto.empresa_id, modelo.nfstock_status == "erro").values(
                nfstock_status=None, nfstock_tentativas=0, nfstock_erro=None, nfstock_proxima_tentativa_em=None,
                nfstock_arquivo_id=None,
            )
        )
    for modelo in (Emissao, EmissaoNfe):
        await session.execute(
            update(modelo).where(
                modelo.empresa_id == contexto.empresa_id, modelo.nfstock_cancel_status == "erro",
            ).values(
                nfstock_cancel_status=None, nfstock_cancel_tentativas=0, nfstock_cancel_erro=None,
                nfstock_cancel_proxima_tentativa_em=None, nfstock_cancel_arquivo_id=None,
            )
        )
    await session.commit()
    return await _situacao_nfstock(session, await session.get(Empresa, contexto.empresa_id))


@router.post("/nfstock/historico", response_model=NfstockOut)
async def enviar_historico_nfstock(
    dados: NfstockHistoricoIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa),
    session: AsyncSession = Depends(get_db),
) -> NfstockOut:
    """Coloca na fila as notas ja emitidas (a partir de `desde`, ou todas). Recua a
    data de inicio da integracao; as notas entram na mesma fila do envio normal."""
    empresa = await session.get(Empresa, contexto.empresa_id)
    if not empresa.nfstock_token_cifrado:
        raise HTTPException(status_code=422, detail="Ligue a integracao com o token antes de enviar o historico")
    desde = datetime.combine(dados.desde or datetime(2000, 1, 1).date(), time.min, tzinfo=timezone.utc)
    if desde < empresa.nfstock_ativo_desde:
        empresa.nfstock_ativo_desde = desde
        await session.commit()
    return await _situacao_nfstock(session, empresa)
