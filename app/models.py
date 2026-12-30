import enum
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Date, DateTime, ForeignKey, Index, LargeBinary, Numeric, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _ambiente_inicial(contexto) -> str:
    ambiente = contexto.get_current_parameters().get("ambiente") or "homologacao"
    return getattr(ambiente, "value", ambiente)


class AmbienteEnum(str, enum.Enum):
    homologacao = "homologacao"
    producao = "producao"


class ProvedorEmissao(str, enum.Enum):
    direto = "direto"
    spedy = "spedy"
    # Forca o endpoint NACIONAL generico (sefin.nfse.gov.br), ignorando
    # qualquer endpoint proprio de municipio (ex.: Belem -- ver
    # MUNICIPIO_DPS_URLS em nfse_core/client.py). "direto" auto-detecta o
    # endpoint proprio quando existe; "nacional" pula essa deteccao de
    # proposito, pra testar/usar o endpoint nacional puro mesmo em
    # municipios com endpoint proprio mapeado.
    nacional = "nacional"


class StatusEmissao(str, enum.Enum):
    aguardando_emissao = "aguardando_emissao"
    pendente = "pendente"
    autorizada = "autorizada"
    rejeitada = "rejeitada"
    cancelada = "cancelada"
    cancelamento_pendente = "cancelamento_pendente"
    erro_cancelamento = "erro_cancelamento"
    aguardando_confirmacao = "aguardando_confirmacao"
    cancelamento_aguardando_confirmacao = "cancelamento_aguardando_confirmacao"
    recusado = "recusado"


class OrigemEmissao(str, enum.Enum):
    webhook = "webhook"
    manual = "manual"
    csv = "csv"


class PapelUsuario(str, enum.Enum):
    admin = "admin"
    operador = "operador"


class Plano(Base):
    __tablename__ = "planos"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)
    limite_empresas: Mapped[int] = mapped_column(nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class Empresa(Base):
    __tablename__ = "empresas"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cnpj: Mapped[str] = mapped_column(String(14), unique=True, nullable=False)
    # Nullable: alguns municipios (sem cadastro complementar no CNC NFS-e)
    # rejeitam a DPS se a IM vier preenchida (SEFIN E0120).
    inscricao_municipal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    municipio_ibge: Mapped[str] = mapped_column(String(7), nullable=False)
    # Codigo IBGE de onde o SERVICO e prestado (cLocPrestacao) -- so difere de
    # municipio_ibge quando a empresa presta servico fora do proprio municipio.
    # Nulo: nfse_core cai de volta pro municipio_ibge (comportamento padrao).
    local_prestacao_ibge: Mapped[str | None] = mapped_column(String(7), nullable=True)
    op_simp_nac: Mapped[int] = mapped_column(nullable=False)
    # Regime de apuracao do Simples Nacional (regApTribSN) -- so relevante
    # quando op_simp_nac=3 (ME/EPP). Opcional no XSD, mas confirmado ao vivo
    # (E0160) que a SEFIN/Belem rejeita op_simp_nac=3 sem esse campo.
    # 1=tributos federais e municipal apurados pelo SN (caso comum);
    # 2=federais pelo SN, ISSQN por fora; 3=federais e municipal por fora do SN.
    regime_apuracao_sn: Mapped[int | None] = mapped_column(nullable=True)
    codigo_tributacao: Mapped[str] = mapped_column(String(6), nullable=False)
    # Codigo de tributacao MUNICIPAL (3 digitos, cTribMun) -- tabela propria
    # de cada prefeitura, distinta do codigo nacional acima. So obrigatorio
    # para municipios com validacao propria (ex.: Belem, erro L0017).
    codigo_tributacao_municipal: Mapped[str | None] = mapped_column(String(3), nullable=True)
    # CNAE da atividade (so digitos, ex.: "9601302"). Nao faz parte do XSD da
    # DPS nacional, mas a Spedy tem um campo proprio (cnaeCode) que alguns
    # municipios exigem por fora -- confirmado ao vivo que Belem rejeita a
    # emissao sem ele (L999 "Atividade nao informada").
    cnae: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # Codigo NBS (Nomenclatura Brasileira de Servicos), formato "X.XXXX.XX.XX"
    # -- campo novo do leiaute Nacional NFS-e (reforma tributaria), aceito
    # pela Spedy em POST /service-invoices (nbsCode). Confirmado ao vivo em
    # Belem (05/10, erro E0316 "Codigo da lista NBS informado inexistente
    # tabela de NBS do sistema"): sem mandar isso explicitamente, o que a
    # Spedy deriva sozinha do federalServiceCode nao bate com a tabela da
    # prefeitura. Valor correto por empresa vem da tabela oficial de
    # correlacao LC116->NBS (Anexo VIII, gov.br/nfse) -- nao ha default
    # seguro aqui, depende do item de servico de cada empresa.
    nbs_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Aliquota de ISS em % (ex.: 2 = 2%) -- so usada hoje pra preencher
    # total.issRate no payload da Spedy (ver app/adapters/spedy_payload.py);
    # nula = nao manda o campo (a Spedy trata como opcional).
    aliquota_iss: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    # Reforma tributaria (IBS/CBS, EC 132/2023) -- campos do bloco `ibsCbs`
    # no payload de emissao da Spedy (POST /service-invoices). Os 3 juntos
    # ficam "obrigatorios quando aplicavel" segundo a doc oficial (28/09);
    # so mandamos o bloco quando os 3 estao preenchidos (ver
    # app/adapters/spedy_payload.py). Precisam ser os valores REAIS que o
    # contador da empresa fornecer -- nao ha default seguro aqui.
    ibs_cbs_cst: Mapped[int | None] = mapped_column(nullable=True)
    ibs_cbs_classificacao: Mapped[int | None] = mapped_column(nullable=True)
    ibs_cbs_codigo_indicador_operacao: Mapped[str | None] = mapped_column(String(20), nullable=True)
    descricao_servico_padrao: Mapped[str] = mapped_column(String(2000), nullable=False)
    ambiente: Mapped[AmbienteEnum] = mapped_column(
        String(20), default=AmbienteEnum.homologacao, nullable=False
    )
    # `ambiente` acima e o da NFS-e. NF-e e NFC-e tem servidores e testes
    # proprios na SEFAZ: cada uma tem o seu ambiente. Empresa nova nasce com
    # os tres iguais (o default copia o `ambiente` informado no INSERT).
    ambiente_nfe: Mapped[AmbienteEnum] = mapped_column(
        String(20), default=lambda ctx: _ambiente_inicial(ctx), nullable=False,
    )
    ambiente_nfce: Mapped[AmbienteEnum] = mapped_column(
        String(20), default=lambda ctx: _ambiente_inicial(ctx), nullable=False,
    )
    # "1" (serie 00001) e reservada ao sistema MUNICIPAL proprio de geracao
    # de NFS-e -- confirmado ao vivo em Belem (05/10, erro L0022): quem
    # emite por fora (API/integrador, nosso caso) precisa de serie entre
    # 10001 e 49999. Esse e um padrao do leiaute Nacional NFS-e (nao so de
    # Belem), entao o default de empresa nova ja comeca dentro da faixa
    # certa -- evita a mesma rejeicao na primeira emissao de cada empresa.
    serie: Mapped[str] = mapped_column(String(5), default="10001", nullable=False)
    proximo_numero: Mapped[int] = mapped_column(default=1, nullable=False)
    # Numeracao PROPRIA da NF-e modelo 55 -- documento fiscal distinto da
    # NFS-e, nao pode compartilhar serie/proximo_numero acima (ver
    # app/numeracao.py:reservar_proximo_numero_nfe). Sem regra conhecida de
    # faixa reservada como a da NFS-e, entao "1"; confirmar no spike de
    # homologacao da Fase 1, como todo detalhe de leiaute deste projeto.
    serie_nfe: Mapped[str] = mapped_column(String(3), default="1", server_default="1", nullable=False)
    proximo_numero_nfe: Mapped[int] = mapped_column(default=1, server_default="1", nullable=False)
    # Numeracao PROPRIA da NFC-e (modelo 65): serie e sequencia independentes da NF-e.
    serie_nfce: Mapped[str] = mapped_column(String(3), default="1", server_default="1", nullable=False)
    proximo_numero_nfce: Mapped[int] = mapped_column(default=1, server_default="1", nullable=False)
    # Como os pedidos de servico vindos da Stone viram nota: "manual" (aguardam
    # aprovacao) ou "automatico" (nascem ja pendentes, com numero reservado).
    modo_emissao_stone: Mapped[str] = mapped_column(
        String(12), default="manual", server_default="manual", nullable=False,
    )
    certificado_pfx_cifrado: Mapped[str] = mapped_column(Text, nullable=False)
    certificado_senha_cifrada: Mapped[str | None] = mapped_column(Text, nullable=True)
    certificado_valido_ate: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    webhook_token_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    razao_social: Mapped[str | None] = mapped_column(String(200), nullable=True)
    logradouro: Mapped[str | None] = mapped_column(String(200), nullable=True)
    numero: Mapped[str | None] = mapped_column(String(20), nullable=True)
    complemento: Mapped[str | None] = mapped_column(String(100), nullable=True)
    bairro: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cep: Mapped[str | None] = mapped_column(String(8), nullable=True)
    # Dados fiscais para NF-e modelo 55 (mercadorias). crt: 1=Simples Nacional,
    # 2=Simples Nacional excesso de sublimite, 3=Regime Normal.
    inscricao_estadual: Mapped[str | None] = mapped_column(String(20), nullable=True)
    crt: Mapped[int | None] = mapped_column(nullable=True)
    uf: Mapped[str | None] = mapped_column(String(2), nullable=True)
    # Emitente da NF-e (grupo emit): nome fantasia e telefone sao opcionais no
    # leiaute; o nome do municipio (xMun) sai da tabela do IBGE pelo
    # municipio_ibge, sem coluna propria.
    nome_fantasia: Mapped[str | None] = mapped_column(String(60), nullable=True)
    telefone: Mapped[str | None] = mapped_column(String(14), nullable=True)
    # Aliquota (%) de credito de ICMS do Simples Nacional (pCredSN), exigida
    # no item com CSOSN 101. Vem da faixa de faturamento da empresa (o
    # contador informa); sem ela, CSOSN 101 e recusado na montagem.
    aliquota_credito_sn: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    # NFC-e (modelo 65): CSC (codigo de seguranca do contribuinte, gerado no
    # portal da SEFAZ) e seu identificador (6 digitos). Entram no hash do QR
    # Code; o CSC e segredo, guardado cifrado como a senha do certificado.
    nfce_id_csc: Mapped[str | None] = mapped_column(String(6), nullable=True)
    nfce_csc_cifrado: Mapped[str | None] = mapped_column(Text, nullable=True)

    def ambiente_do_modelo(self, modelo: int) -> AmbienteEnum:
        """Ambiente de uma nota NOVA do modelo (65 = NFC-e, demais = NF-e)."""
        proprio = self.ambiente_nfce if modelo == 65 else self.ambiente_nfe
        # Objeto ainda nao gravado (o default so roda no INSERT): vale o geral.
        return AmbienteEnum(proprio or self.ambiente)

    @property
    def emite_nfse(self) -> bool:
        """Empresa só de NF-e/NFC-e grava os dados de NFS-e vazios no cadastro."""
        return bool((self.codigo_tributacao or "").strip())

    @property
    def emite_nfe(self) -> bool:
        """Usa NF-e: sem inscricao estadual a SEFAZ nao aceita nenhuma."""
        return bool((self.inscricao_estadual or "").strip())

    @property
    def emite_nfce(self) -> bool:
        """Usa NFC-e: sem CSC nao da para montar o QR Code."""
        return self.nfce_csc_configurado

    @property
    def nfce_csc_configurado(self) -> bool:
        return bool(self.nfce_id_csc and self.nfce_csc_cifrado)
    # Provedor usado para TODAS as operacoes fiscais desta empresa (emissao,
    # cancelamento, consulta, PDF) -- "spedy" exige spedy_empresa_id e
    # spedy_api_key_cifrada preenchidos (provisionamento em PUT /empresas/mim).
    provedor_emissao: Mapped[ProvedorEmissao] = mapped_column(
        String(20), default=ProvedorEmissao.direto, nullable=False
    )
    spedy_empresa_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    spedy_api_key_cifrada: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Integracao NFstock (Alterdata): token de integracao cifrado (Opcoes da Conta >
    # Integracao no site deles). So notas criadas depois de nfstock_ativo_desde sao
    # enviadas -- ligar a integracao nao despeja o historico inteiro la.
    nfstock_token_cifrado: Mapped[str | None] = mapped_column(Text, nullable=True)
    nfstock_ativo_desde: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Documentos de entrada (NF-e/CT-e recebidos): guarda o XML X dias, envia por e-mail
    # e apaga Y dias depois do envio.
    entrada_ativa: Mapped[bool] = mapped_column(default=False, server_default=text("false"), nullable=False)
    entrada_dias_guarda: Mapped[int] = mapped_column(default=30, server_default=text("30"), nullable=False)
    entrada_dias_pos_envio: Mapped[int] = mapped_column(default=30, server_default=text("30"), nullable=False)
    # Responsavel pela licenca desta empresa — conta contra plano.limite_empresas
    # do titular. Nullable no banco por decisao do plano de implementacao
    # (docs/superpowers/plans/2026-08-12-multiempresa-licenciamento-plan.md) —
    # a obrigatoriedade real vem de scripts/criar_empresa.py.
    titular_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)

    emissoes: Mapped[list["Emissao"]] = relationship(back_populates="empresa")
    usuario_empresas: Mapped[list["UsuarioEmpresa"]] = relationship(back_populates="empresa")


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    senha_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    eh_admin_plataforma: Mapped[bool] = mapped_column(default=False, nullable=False)
    plano_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("planos.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)

    usuario_empresas: Mapped[list["UsuarioEmpresa"]] = relationship(back_populates="usuario")


class UsuarioEmpresa(Base):
    __tablename__ = "usuario_empresas"
    __table_args__ = (
        UniqueConstraint("usuario_id", "empresa_id", name="uq_usuario_empresa"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    papel: Mapped[PapelUsuario] = mapped_column(String(20), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)

    usuario: Mapped["Usuario"] = relationship(back_populates="usuario_empresas")
    empresa: Mapped["Empresa"] = relationship(back_populates="usuario_empresas")


class Convite(Base):
    __tablename__ = "convites"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    empresa_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("empresas.id"), nullable=True)
    papel: Mapped[PapelUsuario | None] = mapped_column(String(20), nullable=True)
    plano_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("planos.id"), nullable=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    aceito_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    criado_por_usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class RedefinicaoSenha(Base):
    __tablename__ = "redefinicoes_senha"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class Cliente(Base):
    __tablename__ = "clientes"
    __table_args__ = (
        Index(
            "ix_clientes_empresa_cpf_cnpj",
            "empresa_id", "cpf_cnpj",
            unique=True,
            postgresql_where=text("cpf_cnpj IS NOT NULL"),
        ),
        Index(
            "ix_clientes_empresa_padrao_csv",
            "empresa_id",
            unique=True,
            postgresql_where=text("eh_padrao_csv = true"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    cpf_cnpj: Mapped[str | None] = mapped_column(String(14), nullable=True)
    nome: Mapped[str] = mapped_column(String(300), nullable=False)
    email: Mapped[str | None] = mapped_column(String(80), nullable=True)
    telefone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    inscricao_estadual: Mapped[str | None] = mapped_column(String(20), nullable=True)
    inscricao_municipal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    logradouro: Mapped[str | None] = mapped_column(String(200), nullable=True)
    numero: Mapped[str | None] = mapped_column(String(20), nullable=True)
    complemento: Mapped[str | None] = mapped_column(String(100), nullable=True)
    bairro: Mapped[str | None] = mapped_column(String(100), nullable=True)
    municipio_ibge: Mapped[str | None] = mapped_column(String(7), nullable=True)
    uf: Mapped[str | None] = mapped_column(String(2), nullable=True)
    cep: Mapped[str | None] = mapped_column(String(8), nullable=True)
    eh_padrao_csv: Mapped[bool] = mapped_column(default=False, nullable=False)
    ativo: Mapped[bool] = mapped_column(default=True, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_agora, onupdate=_agora, nullable=False
    )


class ModeloDescricao(Base):
    __tablename__ = "modelos_descricao"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    # Nulo = modelo geral (aparece pra qualquer cliente); preenchido = so
    # aparece quando esse cliente especifico esta selecionado na emissao.
    cliente_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    titulo: Mapped[str] = mapped_column(String(80), nullable=False)
    texto: Mapped[str] = mapped_column(String(2000), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class Emissao(Base):
    __tablename__ = "emissoes"
    __table_args__ = (
        Index(
            "ix_emissoes_empresa_stone_charge_id",
            "empresa_id", "stone_charge_id",
            unique=True,
            postgresql_where=text("stone_charge_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    cliente_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    origem: Mapped[OrigemEmissao] = mapped_column(String(20), nullable=False)
    stone_charge_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[StatusEmissao] = mapped_column(String(40), nullable=False)
    serie: Mapped[str | None] = mapped_column(String(5), nullable=True)
    numero: Mapped[int | None] = mapped_column(nullable=True)
    dps_id: Mapped[str | None] = mapped_column(String(45), nullable=True)
    chave_acesso: Mapped[str | None] = mapped_column(String(50), nullable=True)
    spedy_nota_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    xml_dps: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    xml_nfse: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    erros: Mapped[str | None] = mapped_column(Text, nullable=True)
    resposta_bruta: Mapped[str | None] = mapped_column(Text, nullable=True)
    requisicao_bruta: Mapped[str | None] = mapped_column(Text, nullable=True)
    tomador_cpf_cnpj: Mapped[str | None] = mapped_column(String(14), nullable=True)
    tomador_nome: Mapped[str | None] = mapped_column(String(300), nullable=True)
    tomador_email: Mapped[str | None] = mapped_column(String(80), nullable=True)
    descricao: Mapped[str] = mapped_column(String(2000), nullable=False)
    valor: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    competencia: Mapped[date] = mapped_column(Date, nullable=False)
    # Data de vencimento vinda do relatorio da Stone (dia exato, nao truncada
    # pro mes como a `competencia`) -- permite agrupar/filtrar valores por
    # data de operacao. Nula pra emissoes manuais/webhook, que nao tem essa
    # informacao.
    data_vencimento: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Vindos do relatorio de vendas da Stone (planilha XLSX/CSV) -- ver
    # app/adapters/stone_vendas.py. Nulos pra emissoes manuais/webhook.
    produto: Mapped[str | None] = mapped_column(String(30), nullable=True)
    tipo_produto: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bandeira: Mapped[str | None] = mapped_column(String(30), nullable=True)
    codigo_autorizacao: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Preenchido so na importacao de CSV de periodo retroativo: sobrescreve o
    # dhEmi da DPS (que por padrao e o momento real da emissao) pela data do
    # pagamento historico, permitindo notas de vendas ja passadas.
    dh_emi_original: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    criada_por_usuario_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)
    atualizada_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_agora, onupdate=_agora, nullable=False
    )
    motivo_cancelamento: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    cancelada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Reemissao automatica com backoff (ver app/worker.py) -- conta so as
    # tentativas AUTOMATICAS; "Reemitir" manual sempre zera os dois campos
    # (reinicio limpo, nao soma com o contador automatico).
    tentativas_reemissao: Mapped[int] = mapped_column(default=0, nullable=False)
    proxima_tentativa_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Ambiente (homologacao/producao) de empresa.ambiente NO MOMENTO do
    # envio real mais recente (ver app/worker.py) -- nao o ambiente atual
    # da empresa, que pode ter mudado depois (confirmado necessario: essa
    # mesma empresa foi alternada entre homologacao/producao varias vezes
    # ao longo desta sessao pra testar a Spedy). Nulo pra notas emitidas
    # antes deste campo existir -- nao da pra inferir com confianca qual
    # era o ambiente na hora de cada uma.
    ambiente: Mapped[AmbienteEnum | None] = mapped_column(String(20), nullable=True)

    # Envio ao NFstock (ver app/nfstock.py): nulo = ainda nao enviada; "enviado" =
    # arquivo no S3, aguardando o processamento deles; "confirmado"; "erro" (log em
    # nfstock_erro, sem nova tentativa automatica depois do limite).
    nfstock_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nfstock_arquivo_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nfstock_erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    nfstock_tentativas: Mapped[int] = mapped_column(default=0, server_default="0", nullable=False)
    nfstock_proxima_tentativa_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # XML do evento de cancelamento registrado na SEFIN (so no provedor direto/nacional;
    # a Spedy nao devolve esse XML). E o que o NFstock recebe como cancelamento.
    xml_cancelamento: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # Mesmo controle de envio, para o evento de cancelamento (xml_cancelamento).
    nfstock_cancel_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nfstock_cancel_arquivo_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nfstock_cancel_erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    nfstock_cancel_tentativas: Mapped[int] = mapped_column(default=0, server_default="0", nullable=False)
    nfstock_cancel_proxima_tentativa_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    empresa: Mapped["Empresa"] = relationship(back_populates="emissoes")


class Produto(Base):
    __tablename__ = "produtos"
    __table_args__ = (
        UniqueConstraint("empresa_id", "codigo_interno", name="uq_produto_empresa_codigo_interno"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    codigo_interno: Mapped[str] = mapped_column(String(60), nullable=False)
    descricao: Mapped[str] = mapped_column(String(120), nullable=False)
    ncm: Mapped[str] = mapped_column(String(8), nullable=False)
    cfop_padrao: Mapped[str] = mapped_column(String(4), nullable=False)
    unidade: Mapped[str] = mapped_column(String(6), nullable=False)
    # Exatamente um dos dois e preenchido: cst_icms no regime normal, csosn_icms
    # no Simples Nacional (CRT 1/2) -- a validacao cruzada fica para a camada de
    # servico, nao no banco.
    cst_icms: Mapped[str | None] = mapped_column(String(3), nullable=True)
    csosn_icms: Mapped[str | None] = mapped_column(String(3), nullable=True)
    valor_unitario_padrao: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    eh_substituicao_tributaria: Mapped[bool] = mapped_column(default=False, nullable=False)
    # Campos do grupo <comb> da NF-e (combustiveis); aliquota_ad_rem_icms (R$ por
    # litro) so se aplica a combustivel sujeito ao ICMS monofasico.
    codigo_anp: Mapped[str | None] = mapped_column(String(9), nullable=True)
    descricao_anp: Mapped[str | None] = mapped_column(String(95), nullable=True)
    percentual_biodiesel: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    aliquota_ad_rem_icms: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    # Origem da mercadoria (orig, tabela A do ICMS): 0 nacional, 1/2
    # estrangeira (importacao direta / adquirida no mercado interno), 3-8 demais.
    origem: Mapped[int] = mapped_column(default=0, server_default="0", nullable=False)
    # GTIN/EAN (codigo de barras). Sem ele a NF-e leva "SEM GTIN".
    gtin: Mapped[str | None] = mapped_column(String(14), nullable=True)
    # Aliquota interna do ICMS (%) usada na venda dentro do estado com CST
    # 00/90 ou CSOSN 900 (pICMS). Venda interestadual usa a alíquota
    # interestadual, nao esta.
    aliquota_icms: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    # PIS/COFINS: CST da tabela da Receita e aliquota (%). Nulos = padrao do
    # Simples Nacional (CST 49 sem valor); no Regime Normal sao exigidos.
    cst_pis: Mapped[str | None] = mapped_column(String(2), nullable=True)
    aliquota_pis: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    cst_cofins: Mapped[str | None] = mapped_column(String(2), nullable=True)
    aliquota_cofins: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    # CEST (7 digitos): mercadoria sujeita a ST/antecipacao ou monofasico (GLP 0601100).
    cest: Mapped[str | None] = mapped_column(String(7), nullable=True)
    # Unidade de tributacao diferente da de venda: botijao P13 vendido em UN e
    # tributado em KG -> unidade_tributavel "KG", fator 13 (kg por unidade).
    unidade_tributavel: Mapped[str | None] = mapped_column(String(6), nullable=True)
    fator_unidade_tributavel: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    ativo: Mapped[bool] = mapped_column(default=True, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class FormaPagamento(Base):
    """Forma de pagamento cadastrada pela empresa para NF-e/NFC-e (tPag).

    cnpj_credenciadora e bandeira (tBand) so existem para cartao (03/04) e
    saem no grupo <card> do XML quando os dois estao preenchidos."""
    __tablename__ = "formas_pagamento"
    __table_args__ = (
        UniqueConstraint("empresa_id", "nome", name="uq_forma_pagamento_empresa_nome"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    nome: Mapped[str] = mapped_column(String(60), nullable=False)
    codigo_tpag: Mapped[str] = mapped_column(String(2), nullable=False)
    cnpj_credenciadora: Mapped[str | None] = mapped_column(String(14), nullable=True)
    bandeira: Mapped[str | None] = mapped_column(String(2), nullable=True)
    ativo: Mapped[bool] = mapped_column(default=True, server_default="true", nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class EmissaoNfe(Base):
    __tablename__ = "emissoes_nfe"
    __table_args__ = (
        UniqueConstraint(
            "empresa_id", "modelo", "serie", "numero", name="uq_emissao_nfe_empresa_modelo_serie_numero",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    # 55 = NF-e, 65 = NFC-e. Cada modelo tem a propria numeracao na empresa.
    modelo: Mapped[int] = mapped_column(default=55, server_default="55", nullable=False)
    # Destinatario (reaproveita Cliente, que ja guarda UF/endereco completo).
    # Nulo so na NFC-e com consumidor nao identificado.
    cliente_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    serie: Mapped[str] = mapped_column(String(3), nullable=False)
    numero: Mapped[int] = mapped_column(nullable=False)
    # Chave de acesso NF-e tem 44 digitos (diferente dos 50 da NFS-e).
    chave_acesso: Mapped[str | None] = mapped_column(String(44), nullable=True)
    status: Mapped[StatusEmissao] = mapped_column(String(40), nullable=False)
    xml_nfe: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    protocolo_autorizacao: Mapped[str | None] = mapped_column(String(20), nullable=True)
    erros: Mapped[str | None] = mapped_column(Text, nullable=True)
    resposta_bruta: Mapped[str | None] = mapped_column(Text, nullable=True)
    requisicao_bruta: Mapped[str | None] = mapped_column(Text, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)
    # Reemissao automatica com backoff (mesma mecanica de Emissao -- ver
    # _agendar_proxima_tentativa em app/worker.py).
    tentativas_reemissao: Mapped[int] = mapped_column(default=0, server_default="0", nullable=False)
    proxima_tentativa_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Justificativa (xJust, 15-255 caracteres) do pedido de cancelamento --
    # gravada por POST /emissoes-nfe/{id}/cancelar; o worker envia o evento a
    # SEFAZ (processar_um_cancelamento_pendente_nfe).
    justificativa_cancelamento: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Ambiente (homologacao/producao) para o qual a chave/xml_nfe desta linha
    # foram montados e enviados -- mesmo papel de Emissao.ambiente (NFS-e).
    # Gravado UMA vez, no mesmo commit que grava chave_acesso/xml_nfe na
    # primeira montagem (ver processar_uma_pendente_nfe), e nunca mais muda:
    # toda retentativa consulta/reenvia NESTE ambiente, nunca no
    # empresa.ambiente atual (a empresa pode alternar a qualquer momento via
    # PUT /empresas/mim -- sem isso, uma nota de teste viraria documento
    # fiscal real, ou a consulta de uma nota de producao iria pra SEFAZ de
    # homologacao, que responde 217 e dispara reenvio no lugar errado). Nulo
    # so enquanto a linha nunca foi montada (chave_acesso tambem nula).
    ambiente: Mapped[AmbienteEnum | None] = mapped_column(String(20), nullable=True)
    # Dados da operacao escolhidos na emissao (ide/transp/pag/infAdic).
    natureza_operacao: Mapped[str] = mapped_column(
        String(60), default="VENDA DE MERCADORIA", server_default="VENDA DE MERCADORIA", nullable=False,
    )
    # indPres: 1 presencial, 2 internet, 3 teleatendimento, 5 presencial fora
    # do estabelecimento, 9 outros (nao presencial).
    indicador_presenca: Mapped[int] = mapped_column(default=9, server_default="9", nullable=False)
    # modFrete: 0 por conta do emitente, 1 do destinatario, 2 terceiros, 9 sem frete.
    modalidade_frete: Mapped[int] = mapped_column(default=9, server_default="9", nullable=False)
    # tPag (meio de pagamento): 01 dinheiro, 03 credito, 04 debito, 15 boleto, 17 PIX, 99 outros.
    forma_pagamento: Mapped[str] = mapped_column(String(2), default="17", server_default="17", nullable=False)
    # Copia da forma cadastrada no momento da emissao (editar o cadastro depois
    # nao altera a nota): nome (xPag do tPag 99) e dados do <card>.
    nome_pagamento: Mapped[str | None] = mapped_column(String(60), nullable=True)
    cnpj_credenciadora: Mapped[str | None] = mapped_column(String(14), nullable=True)
    bandeira_pagamento: Mapped[str | None] = mapped_column(String(2), nullable=True)
    informacoes_complementares: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Quando a SEFAZ autorizou -- o cancelamento tem prazo contado daqui.
    autorizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Cancelamento homologado: protocolo do evento e o procEventoNFe (evento
    # assinado + retorno da SEFAZ), que e o comprovante a guardar.
    protocolo_cancelamento: Mapped[str | None] = mapped_column(String(20), nullable=True)
    xml_cancelamento: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    cancelada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Envio ao NFstock (ver app/nfstock.py): nulo = ainda nao enviada; "enviado" =
    # arquivo no S3, aguardando o processamento deles; "confirmado"; "erro" (log em
    # nfstock_erro, sem nova tentativa automatica depois do limite).
    nfstock_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nfstock_arquivo_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nfstock_erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    nfstock_tentativas: Mapped[int] = mapped_column(default=0, server_default="0", nullable=False)
    nfstock_proxima_tentativa_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Mesmo controle de envio, para o evento de cancelamento (xml_cancelamento).
    nfstock_cancel_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nfstock_cancel_arquivo_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nfstock_cancel_erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    nfstock_cancel_tentativas: Mapped[int] = mapped_column(default=0, server_default="0", nullable=False)
    nfstock_cancel_proxima_tentativa_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ItemEmissaoNfe(Base):
    __tablename__ = "itens_emissao_nfe"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    emissao_nfe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("emissoes_nfe.id"), nullable=False)
    produto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("produtos.id"), nullable=False)
    quantidade: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    valor_unitario: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    valor_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    # Pode sobrescrever Produto.cfop_padrao por emissao.
    cfop: Mapped[str] = mapped_column(String(4), nullable=False)
    base_icms: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    valor_icms: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # Partilha do ICMS (EC 87/2015) -- so em venda interestadual para nao
    # contribuinte (cliente sem IE); nulos na venda interna e no B2B interestadual.
    valor_icms_uf_remetente: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    valor_icms_uf_destino: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    valor_fcp: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # Aliquota interna do ICMS na UF de destino (%), informada por quem cria a
    # emissao e consumida pelo worker (ItemPedido.aliquota_interna_destino).
    # Obrigatoria so em venda interestadual para nao contribuinte (cliente sem
    # IE) -- sem ela o calculo do DIFAL
    # levanta AliquotaInterestadualInvalida (app/adapters/icms.py).
    aliquota_interna_destino: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)


class RascunhoNfe(Base):
    """Preenchimento salvo da tela Emitir NF-e/NFC-e, para continuar depois.

    `dados` e o estado do formulario, opaco ao backend (quem valida e a
    emissao). Nunca reserva numero de nota. Visivel a todos os usuarios da
    empresa; o ultimo que salva vence.
    """

    __tablename__ = "rascunhos_nfe"
    __table_args__ = (Index("ix_rascunhos_nfe_empresa_modelo", "empresa_id", "modelo"),)

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    modelo: Mapped[int] = mapped_column(nullable=False)
    dados: Mapped[dict] = mapped_column(JSONB, nullable=False)
    resumo: Mapped[str] = mapped_column(String(120), nullable=False)
    criado_por_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    atualizado_por_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class MonitorNfse(Base):
    """Posicao da leitura de NFS-e de uma empresa no Ambiente de Dados Nacional."""

    __tablename__ = "monitor_nfse"

    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), primary_key=True)
    # CNPJ a que o ultimo_nsu se refere: se o da empresa mudar, recomeca do zero.
    cnpj: Mapped[str] = mapped_column(String(14), nullable=False)
    ultimo_nsu: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    proxima_consulta_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_agora, nullable=False, index=True
    )
    ultima_consulta_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Ha mais lotes a buscar (ou uma consulta em andamento agora).
    em_carga: Mapped[bool] = mapped_column(default=False, nullable=False)
    novas: Mapped[int] = mapped_column(default=0, nullable=False)
    ultimo_erro: Mapped[str | None] = mapped_column(Text, nullable=True)


class NotaNacional(Base):
    """NFS-e recebida do ADN. Independente de `emissoes`, que nunca e alterada."""

    __tablename__ = "notas_nacionais"
    __table_args__ = (
        UniqueConstraint("empresa_id", "cnpj", "chave_acesso", name="uq_notas_nacionais_chave"),
        Index("ix_notas_nacionais_competencia", "empresa_id", "cnpj", "competencia"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    cnpj: Mapped[str] = mapped_column(String(14), nullable=False)
    chave_acesso: Mapped[str] = mapped_column(String(50), nullable=False)
    nsu: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # prestador | tomador | intermediario | ilegivel (XML guardado, sem campos)
    papel: Mapped[str] = mapped_column(String(15), nullable=False)
    # autorizada | cancelada | substituida
    situacao: Mapped[str] = mapped_column(String(15), default="autorizada", nullable=False)
    numero: Mapped[str | None] = mapped_column(String(20), nullable=True)
    serie_dps: Mapped[str | None] = mapped_column(String(5), nullable=True)
    numero_dps: Mapped[str | None] = mapped_column(String(15), nullable=True)
    emitida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    competencia: Mapped[date | None] = mapped_column(Date, nullable=True)
    prestador_doc: Mapped[str | None] = mapped_column(String(40), nullable=True)
    prestador_nome: Mapped[str | None] = mapped_column(String(300), nullable=True)
    tomador_doc: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tomador_nome: Mapped[str | None] = mapped_column(String(300), nullable=True)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    valor_servico: Mapped[Decimal | None] = mapped_column(Numeric(17, 2), nullable=True)
    valor_liquido: Mapped[Decimal | None] = mapped_column(Numeric(17, 2), nullable=True)
    valor_iss: Mapped[Decimal | None] = mapped_column(Numeric(17, 2), nullable=True)
    iss_retido: Mapped[bool] = mapped_column(default=False, nullable=False)
    emitida_pelo_portal: Mapped[bool] = mapped_column(default=False, nullable=False)
    xml: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    recebida_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class EventoNotaNacional(Base):
    """Evento (cancelamento, substituicao...) recebido do ADN."""

    __tablename__ = "eventos_notas_nacionais"
    __table_args__ = (
        UniqueConstraint("empresa_id", "cnpj", "nsu", name="uq_eventos_notas_nacionais_nsu"),
        Index("ix_eventos_notas_nacionais_chave", "empresa_id", "cnpj", "chave_acesso"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    cnpj: Mapped[str] = mapped_column(String(14), nullable=False)
    chave_acesso: Mapped[str] = mapped_column(String(50), nullable=False)
    nsu: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tipo: Mapped[str] = mapped_column(String(60), nullable=False)
    xml: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    recebido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)


class DistribuicaoDfe(Base):
    """Cursor de NSU da Distribuicao DF-e, por empresa e tipo (nfe | cte)."""

    __tablename__ = "distribuicao_dfe"
    __table_args__ = (UniqueConstraint("empresa_id", "tipo", name="uq_distribuicao_dfe_empresa_tipo"),)

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    tipo: Mapped[str] = mapped_column(String(3), nullable=False)
    # CNPJ a que o ultimo_nsu se refere: se o da empresa mudar, recomeca do zero.
    cnpj: Mapped[str] = mapped_column(String(14), nullable=False)
    ultimo_nsu: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    max_nsu: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    proxima_consulta_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_agora, nullable=False, index=True
    )
    ultima_consulta_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ultimo_erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    em_carga: Mapped[bool] = mapped_column(default=False, nullable=False)


class DocumentoEntrada(Base):
    """NF-e/CT-e recebido. O XML e depositado ate ser enviado por e-mail e entao apagado."""

    __tablename__ = "documentos_entrada"
    __table_args__ = (
        UniqueConstraint("empresa_id", "tipo", "chave_acesso", name="uq_documentos_entrada_chave"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False, index=True)
    tipo: Mapped[str] = mapped_column(String(3), nullable=False)
    chave_acesso: Mapped[str] = mapped_column(String(44), nullable=False)
    nsu: Mapped[int] = mapped_column(BigInteger, nullable=False)
    emitente_cnpj: Mapped[str | None] = mapped_column(String(14), nullable=True)
    emitente_nome: Mapped[str | None] = mapped_column(String(300), nullable=True)
    valor: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    emitida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelada: Mapped[bool] = mapped_column(default=False, server_default=text("false"), nullable=False)
    # resumo | completo | sem_xml_completo
    situacao_xml: Mapped[str] = mapped_column(String(20), nullable=False)
    xml: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    recebido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)
    # Ciencia da Operacao: None | registrada | erro
    ciencia_status: Mapped[str | None] = mapped_column(String(10), nullable=True)
    ciencia_tentativas: Mapped[int] = mapped_column(default=0, server_default=text("0"), nullable=False)
    ciencia_proxima_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ciencia_erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    excluir_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    excluido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    envio_tentativas: Mapped[int] = mapped_column(default=0, server_default=text("0"), nullable=False)
    envio_proxima_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    envio_erro: Mapped[str | None] = mapped_column(Text, nullable=True)


class DestinatarioEntrada(Base):
    """E-mail que recebe os XMLs de entrada. So conta depois de confirmado."""

    __tablename__ = "destinatarios_entrada"
    __table_args__ = (UniqueConstraint("empresa_id", "email", name="uq_destinatarios_entrada_email"),)

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    empresa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    token_confirmacao: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    confirmado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_agora, nullable=False)
