import json
import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

# Os limites abaixo espelham a largura das colunas em app/models.py. Sem eles,
# entrada maior que a coluna nao vira 422 (erro do cliente) e sim 500 — o
# Postgres so reclama na hora do INSERT (StringDataRightTruncationError).
TAMANHO_NOME = 300        # Emissao.tomador_nome String(300)
TAMANHO_DESCRICAO = 2000  # Emissao.descricao String(2000)
TAMANHO_EMAIL = 80        # Emissao.tomador_email String(80)
TAMANHO_EMAIL_USUARIO = 255  # Usuario.email String(255)
# Emissao.valor e Numeric(14, 2): 12 digitos inteiros + 2 decimais. Acima
# disso o proprio Postgres recusa (numeric field overflow). O limite aqui e
# so a barreira contra o 500 — nao e regra de negocio.
VALOR_MAXIMO = Decimal("999999999999.99")
# bcrypt recusa segredo com mais de 72 bytes (levanta ValueError em hashpw).
TAMANHO_SENHA_MAX = 72


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ConviteCriarIn(BaseModel):
    email: EmailStr = Field(max_length=TAMANHO_EMAIL_USUARIO)
    papel: str | None = None
    plano_id: uuid.UUID | None = None

    @field_validator("papel")
    @classmethod
    def papel_valido(cls, v: str | None) -> str | None:
        if v is not None and v not in ("admin", "operador"):
            raise ValueError("papel deve ser admin ou operador")
        return v


class VincularUsuarioIn(BaseModel):
    email: EmailStr = Field(max_length=TAMANHO_EMAIL_USUARIO)
    papel: str

    @field_validator("papel")
    @classmethod
    def papel_valido(cls, v: str) -> str:
        if v not in ("admin", "operador"):
            raise ValueError("papel deve ser admin ou operador")
        return v


class ConviteOut(BaseModel):
    id: uuid.UUID
    email: str
    empresa_id: uuid.UUID | None
    papel: str | None
    expira_em: datetime

    model_config = {"from_attributes": True}


class ConviteAceitarIn(BaseModel):
    token: str
    senha: str | None = Field(default=None, max_length=TAMANHO_SENHA_MAX)

    @field_validator("senha")
    @classmethod
    def senha_valida(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if len(v) < 8:
            raise ValueError("senha precisa ter ao menos 8 caracteres")
        if len(v.encode()) > TAMANHO_SENHA_MAX:
            raise ValueError(f"senha nao pode passar de {TAMANHO_SENHA_MAX} bytes")
        return v


class EsqueciSenhaIn(BaseModel):
    email: EmailStr = Field(max_length=TAMANHO_EMAIL_USUARIO)


class RedefinirSenhaIn(BaseModel):
    token: str
    nova_senha: str = Field(max_length=TAMANHO_SENHA_MAX)

    @field_validator("nova_senha")
    @classmethod
    def nova_senha_valida(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("senha precisa ter ao menos 8 caracteres")
        if len(v.encode()) > TAMANHO_SENHA_MAX:
            raise ValueError(f"senha nao pode passar de {TAMANHO_SENHA_MAX} bytes")
        return v


class UsuarioPlanoIn(BaseModel):
    email: EmailStr = Field(max_length=TAMANHO_EMAIL_USUARIO)
    plano_id: uuid.UUID

    @field_validator("email", mode="before")
    @classmethod
    def email_normalizado(cls, v):
        return v.strip().lower() if isinstance(v, str) else v


class UsuarioCriarIn(BaseModel):
    email: EmailStr = Field(max_length=TAMANHO_EMAIL_USUARIO)
    senha: str = Field(min_length=8, max_length=TAMANHO_SENHA_MAX)
    plano_id: uuid.UUID

    @field_validator("senha")
    @classmethod
    def senha_valida(cls, v: str) -> str:
        if len(v.encode()) > TAMANHO_SENHA_MAX:
            raise ValueError(f"senha nao pode passar de {TAMANHO_SENHA_MAX} bytes")
        return v


class UsuarioOut(BaseModel):
    id: uuid.UUID
    email: str
    plano_id: uuid.UUID | None = None

    model_config = {"from_attributes": True}


def normalizar_cep(valor: str | None) -> str | None:
    """CEP so com digitos; vazio vira None. A NF-e exige exatamente 8."""
    if valor is None or not valor.strip():
        return None
    digitos = "".join(c for c in valor if c.isdigit())
    if len(digitos) != 8:
        raise ValueError(f"CEP deve ter 8 digitos (recebido: '{valor.strip()}')")
    return digitos


class ClienteCriarIn(BaseModel):
    cpf_cnpj: str | None = Field(default=None, max_length=14)
    nome: str = Field(max_length=TAMANHO_NOME)
    email: str | None = Field(default=None, max_length=TAMANHO_EMAIL)
    telefone: str | None = Field(default=None, max_length=20)
    inscricao_estadual: str | None = Field(default=None, max_length=20)
    inscricao_municipal: str | None = Field(default=None, max_length=20)
    logradouro: str | None = Field(default=None, max_length=200)
    numero: str | None = Field(default=None, max_length=20)
    complemento: str | None = Field(default=None, max_length=100)
    bairro: str | None = Field(default=None, max_length=100)
    municipio_ibge: str | None = Field(default=None, max_length=7)
    uf: str | None = Field(default=None, max_length=2)
    cep: str | None = Field(default=None, max_length=9)

    @field_validator("cep")
    @classmethod
    def cep_valido(cls, v: str | None) -> str | None:
        return normalizar_cep(v)

    @field_validator("cpf_cnpj")
    @classmethod
    def cpf_cnpj_valido(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        digitos = _somente_digitos(v)
        if len(digitos) not in (11, 14):
            raise ValueError("cpf_cnpj, quando informado, deve ter 11 (CPF) ou 14 (CNPJ) digitos")
        return digitos


class ClienteAtualizarIn(ClienteCriarIn):
    ativo: bool = True


class ClienteOut(BaseModel):
    id: uuid.UUID
    cpf_cnpj: str | None
    nome: str
    email: str | None
    telefone: str | None
    inscricao_estadual: str | None
    inscricao_municipal: str | None
    logradouro: str | None
    numero: str | None
    complemento: str | None
    bairro: str | None
    municipio_ibge: str | None
    uf: str | None
    cep: str | None
    ativo: bool

    model_config = {"from_attributes": True}


class ModeloDescricaoCriarIn(BaseModel):
    titulo: str = Field(max_length=80)
    texto: str = Field(max_length=TAMANHO_DESCRICAO)
    cliente_id: uuid.UUID | None = None


class ModeloDescricaoOut(BaseModel):
    id: uuid.UUID
    cliente_id: uuid.UUID | None
    titulo: str
    texto: str

    model_config = {"from_attributes": True}


class EmpresaVinculadaOut(BaseModel):
    empresa_id: uuid.UUID
    cnpj: str
    razao_social: str | None
    papel: str


class TrocarEmpresaIn(BaseModel):
    empresa_id: uuid.UUID


class EmpresaResumoOut(BaseModel):
    id: uuid.UUID
    cnpj: str
    razao_social: str | None

    model_config = {"from_attributes": True}


class EmpresaAtivaOut(BaseModel):
    """O minimo da empresa ativa pra barra superior do frontend -- aberto a
    qualquer membro, ao contrario de EmpresaDetalheOut (/mim, so admin).
    Nao acrescentar campo de cadastro aqui: viraria atalho pro operador
    ler o que /mim protege."""

    cnpj: str
    razao_social: str | None
    # `ambiente` e o da NFS-e; NF-e e NFC-e tem o seu (selo do topo).
    ambiente: str
    ambiente_nfe: str
    ambiente_nfce: str
    emite_nfse: bool = True
    # Documentos que a empresa de fato usa: o selo so compara esses.
    emite_nfe: bool = False
    emite_nfce: bool = False

    model_config = {"from_attributes": True}


class PlanoOut(BaseModel):
    id: uuid.UUID
    nome: str
    limite_empresas: int

    model_config = {"from_attributes": True}


class NumeracaoOut(BaseModel):
    serie: str
    proximo_numero: int

    model_config = {"from_attributes": True}


class EmpresaDetalheOut(BaseModel):
    id: uuid.UUID
    cnpj: str
    inscricao_municipal: str | None
    municipio_ibge: str
    local_prestacao_ibge: str | None
    op_simp_nac: int
    regime_apuracao_sn: int | None
    codigo_tributacao: str
    codigo_tributacao_municipal: str | None
    cnae: str | None
    nbs_code: str | None
    aliquota_iss: Decimal | None
    ibs_cbs_cst: int | None
    ibs_cbs_classificacao: int | None
    ibs_cbs_codigo_indicador_operacao: str | None
    descricao_servico_padrao: str
    emite_nfse: bool = True
    ambiente: str
    ambiente_nfe: str
    ambiente_nfce: str
    certificado_valido_ate: datetime
    razao_social: str | None
    logradouro: str | None
    numero: str | None
    complemento: str | None
    bairro: str | None
    cep: str | None
    provedor_emissao: str
    spedy_empresa_id: str | None
    uf: str | None
    crt: int | None
    inscricao_estadual: str | None
    nome_fantasia: str | None = None
    telefone: str | None = None
    aliquota_credito_sn: Decimal | None = None
    # CSC da NFC-e: so o identificador e se esta configurado -- o codigo nunca sai.
    nfce_id_csc: str | None = None
    nfce_csc_configurado: bool = False

    model_config = {"from_attributes": True}


class NumeracaoIn(BaseModel):
    serie: str = Field(min_length=1, max_length=5)
    proximo_numero: int = Field(ge=1)


class NumeracaoNfeOut(BaseModel):
    """Mesma forma de NumeracaoOut, mas lida de Empresa.serie_nfe/
    proximo_numero_nfe (sequencia propria da NF-e)."""
    serie: str
    proximo_numero: int


class NumeracaoNfeIn(BaseModel):
    # max_length=3 (nao 5 como NumeracaoIn): Empresa.serie_nfe e
    # EmissaoNfe.serie sao String(3).
    serie: str = Field(min_length=1, max_length=3)
    proximo_numero: int = Field(ge=1)


class CancelarEmissaoIn(BaseModel):
    motivo: str = Field(max_length=2000)
    codigo_motivo: str = "9"

    @field_validator("codigo_motivo")
    @classmethod
    def codigo_motivo_valido(cls, v: str) -> str:
        if v not in ("1", "2", "9"):
            raise ValueError("codigo_motivo deve ser 1 (erro na emissao), 2 (servico nao prestado) ou 9 (outros)")
        return v


class EmissaoManualIn(BaseModel):
    cpf_cnpj: str | None = Field(default=None, max_length=20)
    # Opcional: CSV/webhook ja emitem sem tomador identificado (fallback
    # "Consumidor nao identificado" aplicado em nfse_core/dps.py quando ha
    # CPF/CNPJ mas falta o nome) -- emissao avulsa segue a mesma regra.
    nome: str | None = Field(default=None, max_length=TAMANHO_NOME)
    email: str | None = Field(default=None, max_length=TAMANHO_EMAIL)
    descricao: str = Field(max_length=TAMANHO_DESCRICAO)
    valor: Decimal = Field(le=VALOR_MAXIMO)
    competencia: date

    @field_validator("cpf_cnpj")
    @classmethod
    def cpf_cnpj_valido(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        digitos = _somente_digitos(v)
        if len(digitos) not in (11, 14):
            raise ValueError("cpf_cnpj, quando informado, deve ter 11 (CPF) ou 14 (CNPJ) digitos")
        return digitos

    @field_validator("valor")
    @classmethod
    def valor_positivo(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("valor deve ser positivo")
        return v


class EmissoesIdsIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1)


class ExclusaoLoteOut(BaseModel):
    excluidas: int
    puladas: int


class EmissaoLoteOut(BaseModel):
    emitidas: int
    puladas: int


class EmissaoOut(BaseModel):
    id: uuid.UUID
    origem: str
    status: str
    serie: str | None
    numero: int | None
    chave_acesso: str | None
    tomador_cpf_cnpj: str | None
    tomador_nome: str | None
    descricao: str
    valor: Decimal
    competencia: date
    data_vencimento: date | None
    produto: str | None
    tipo_produto: str | None
    bandeira: str | None
    codigo_autorizacao: str | None
    erros: str | None
    tentativas_reemissao: int
    proxima_tentativa_em: datetime | None
    ambiente: str | None

    model_config = {"from_attributes": True}


class ProdutoCriarIn(BaseModel):
    codigo_interno: str = Field(max_length=60)
    descricao: str = Field(max_length=120)
    ncm: str = Field(max_length=8)
    cfop_padrao: str = Field(max_length=4)
    unidade: str = Field(max_length=6)
    cst_icms: str | None = Field(default=None, max_length=3)
    csosn_icms: str | None = Field(default=None, max_length=3)
    valor_unitario_padrao: Decimal | None = Field(default=None)
    eh_substituicao_tributaria: bool = False
    # Grupo <comb> da NF-e: cProdANP (9 digitos), descANP, pBio (so diesel B) e
    # adRemICMS do ICMS monofasico (R$/litro) -- Numeric(5, 2) e Numeric(14, 4).
    codigo_anp: str | None = Field(default=None, pattern=r"^\d{9}$")
    # min_length=2 e o minimo do XSD (descANP e 2-95): sem ele, descANP vazio
    # passaria no pareamento abaixo (que so compara com None) e so seria
    # recusado la na SEFAZ.
    descricao_anp: str | None = Field(default=None, min_length=2, max_length=95)
    percentual_biodiesel: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2,
    )
    aliquota_ad_rem_icms: Decimal | None = Field(default=None, max_digits=14, decimal_places=4)
    origem: int = Field(default=0, ge=0, le=8)
    gtin: str | None = Field(default=None, pattern=r"^(\d{8}|\d{12,14})$")
    aliquota_icms: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    cst_pis: str | None = Field(default=None, pattern=r"^\d{2}$")
    aliquota_pis: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    cst_cofins: str | None = Field(default=None, pattern=r"^\d{2}$")
    aliquota_cofins: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    # CEST com ou sem pontos (06.011.00 ou 0601100); gravado so com digitos.
    cest: str | None = Field(default=None, pattern=r"^\d{7}$")
    # Botijao P13: vendido em UN, tributado em KG, 13 kg por unidade.
    unidade_tributavel: str | None = Field(default=None, max_length=6)
    fator_unidade_tributavel: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=4)

    @field_validator("gtin", "cst_pis", "cst_cofins", "unidade_tributavel", mode="before")
    @classmethod
    def vazio_vira_nulo(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("cest", mode="before")
    @classmethod
    def cest_so_digitos(cls, v):
        if isinstance(v, str):
            v = v.replace(".", "").strip()
            return v or None
        return v

    @field_validator("unidade_tributavel")
    @classmethod
    def unidade_tributavel_maiuscula(cls, v: str | None) -> str | None:
        return v.strip().upper() if v else v

    @model_validator(mode="after")
    def unidade_e_fator_juntos(self) -> "ProdutoCriarIn":
        if (self.unidade_tributavel is None) != (self.fator_unidade_tributavel is None):
            raise ValueError(
                "unidade_tributavel e fator_unidade_tributavel devem ser informados juntos "
                "(ex.: KG e 13 para o botijao P13)"
            )
        return self

    @field_validator("aliquota_ad_rem_icms")
    @classmethod
    def aliquota_ad_rem_positiva(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v <= 0:
            raise ValueError("aliquota_ad_rem_icms, quando informada, deve ser positiva")
        return v

    @model_validator(mode="after")
    def codigo_e_descricao_anp_juntos(self) -> "ProdutoCriarIn":
        # O grupo <comb> exige cProdANP e descANP juntos: so um dos dois gera
        # nota rejeitada na SEFAZ.
        if (self.codigo_anp is None) != (self.descricao_anp is None):
            raise ValueError("codigo_anp e descricao_anp devem ser informados juntos")
        return self


class ProdutoAtualizarIn(ProdutoCriarIn):
    ativo: bool = True


class ItemEmissaoNfeIn(BaseModel):
    produto_id: uuid.UUID
    # max_digits/decimal_places espelham ItemEmissaoNfe Numeric(14, 4): sem
    # isso o Postgres arredondaria em silencio na gravacao e o valor_total
    # calculado aqui deixaria de bater com quantidade x valor_unitario gravados.
    quantidade: Decimal = Field(max_digits=14, decimal_places=4)
    valor_unitario_override: Decimal | None = Field(default=None, max_digits=14, decimal_places=4)
    cfop_override: str | None = Field(default=None, pattern=r"^\d{4}$")
    # Aliquota interna do ICMS na UF de destino (%) -- Numeric(5, 2).
    aliquota_interna_destino: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2,
    )

    @field_validator("quantidade")
    @classmethod
    def quantidade_positiva(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("quantidade deve ser positiva")
        return v

    @field_validator("valor_unitario_override")
    @classmethod
    def valor_unitario_positivo(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v <= 0:
            raise ValueError("valor_unitario_override, quando informado, deve ser positivo")
        return v


FORMAS_PAGAMENTO_NFE = {
    "01": "Dinheiro", "02": "Cheque", "03": "Cartão de crédito", "04": "Cartão de débito",
    "05": "Crédito loja", "10": "Vale alimentação", "11": "Vale refeição", "12": "Vale presente",
    "13": "Vale combustível", "15": "Boleto bancário", "16": "Depósito bancário", "17": "PIX",
    "18": "Transferência bancária", "19": "Programa de fidelidade", "99": "Outros",
}


BANDEIRAS_CARTAO = {
    "01": "Visa", "02": "Mastercard", "03": "American Express", "04": "Sorocred", "05": "Diners Club",
    "06": "Elo", "07": "Hipercard", "08": "Aura", "09": "Cabal", "99": "Outros",
}


class FormaPagamentoIn(BaseModel):
    nome: str = Field(min_length=2, max_length=60)  # limites do xPag
    codigo_tpag: str
    cnpj_credenciadora: str | None = None
    bandeira: str | None = None

    @field_validator("nome")
    @classmethod
    def nome_sem_espacos_nas_pontas(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("nome deve ter pelo menos 2 caracteres")
        return v

    @field_validator("codigo_tpag")
    @classmethod
    def tpag_valido(cls, v: str) -> str:
        if v not in FORMAS_PAGAMENTO_NFE:
            raise ValueError("codigo_tpag fora da tabela de meios de pagamento")
        return v

    @field_validator("cnpj_credenciadora", mode="before")
    @classmethod
    def cnpj_so_digitos(cls, v):
        if isinstance(v, str):
            v = _somente_digitos(v)
            return v or None
        return v

    @field_validator("bandeira", mode="before")
    @classmethod
    def bandeira_vazia_vira_nula(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @model_validator(mode="after")
    def dados_de_cartao(self) -> "FormaPagamentoIn":
        if self.cnpj_credenciadora is not None and len(self.cnpj_credenciadora) != 14:
            raise ValueError("cnpj_credenciadora deve ter 14 digitos")
        if self.bandeira is not None and self.bandeira not in BANDEIRAS_CARTAO:
            raise ValueError("bandeira fora da tabela tBand")
        if (self.cnpj_credenciadora is None) != (self.bandeira is None):
            raise ValueError("cnpj_credenciadora e bandeira devem ser informados juntos")
        if self.bandeira is not None and self.codigo_tpag not in ("03", "04"):
            raise ValueError("CNPJ da credenciadora e bandeira so valem para cartao de credito ou debito")
        return self


class FormaPagamentoAtualizarIn(FormaPagamentoIn):
    ativo: bool = True


class FormaPagamentoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome: str
    codigo_tpag: str
    cnpj_credenciadora: str | None
    bandeira: str | None
    ativo: bool


class EmissaoNfeIn(BaseModel):
    # 55 = NF-e; 65 = NFC-e (cupom ao consumidor final, cliente opcional).
    modelo: int = 55
    cliente_id: uuid.UUID | None = None
    itens: list[ItemEmissaoNfeIn] = Field(min_length=1)
    natureza_operacao: str = Field(default="VENDA DE MERCADORIA", min_length=1, max_length=60)
    indicador_presenca: int = Field(default=9)
    modalidade_frete: int = Field(default=9)
    forma_pagamento: str = Field(default="17")
    # Forma cadastrada pela empresa: quando informada, prevalece sobre forma_pagamento.
    forma_pagamento_id: uuid.UUID | None = None
    informacoes_complementares: str | None = Field(default=None, max_length=5000)
    # Rascunho de onde a nota veio: e apagado junto com a criacao da emissao.
    rascunho_id: uuid.UUID | None = None

    @field_validator("indicador_presenca")
    @classmethod
    def presenca_valida(cls, v: int) -> int:
        if v not in (1, 2, 3, 4, 5, 9):
            raise ValueError("indicador_presenca deve ser 1, 2, 3, 4, 5 ou 9")
        return v

    @field_validator("modelo")
    @classmethod
    def modelo_valido(cls, v: int) -> int:
        if v not in (55, 65):
            raise ValueError("modelo deve ser 55 (NF-e) ou 65 (NFC-e)")
        return v

    @model_validator(mode="after")
    def regras_do_modelo(self) -> "EmissaoNfeIn":
        if self.modelo == 55:
            if self.cliente_id is None:
                raise ValueError("NF-e exige o cliente (destinatário); sem cliente, emita NFC-e")
            if self.indicador_presenca == 4:
                raise ValueError("indicador_presenca 4 (entrega em domicílio) é só da NFC-e")
        elif self.indicador_presenca not in (1, 4):
            raise ValueError("NFC-e é só para venda presencial (1) ou entrega em domicílio (4)")
        return self

    @field_validator("modalidade_frete")
    @classmethod
    def frete_valido(cls, v: int) -> int:
        if v not in (0, 1, 2, 3, 4, 9):
            raise ValueError("modalidade_frete deve ser 0, 1, 2, 3, 4 ou 9")
        return v

    @field_validator("forma_pagamento")
    @classmethod
    def pagamento_valido(cls, v: str) -> str:
        if v not in FORMAS_PAGAMENTO_NFE:
            raise ValueError("forma_pagamento fora da tabela de meios de pagamento")
        return v


LIMITE_DADOS_RASCUNHO = 65536


class RascunhoNfeIn(BaseModel):
    modelo: int
    dados: dict
    resumo: str = Field(min_length=1, max_length=120)

    @field_validator("modelo")
    @classmethod
    def modelo_valido(cls, v: int) -> int:
        if v not in (55, 65):
            raise ValueError("modelo deve ser 55 (NF-e) ou 65 (NFC-e)")
        return v

    @field_validator("dados")
    @classmethod
    def dados_no_limite(cls, v: dict) -> dict:
        if len(json.dumps(v, ensure_ascii=False).encode("utf-8")) > LIMITE_DADOS_RASCUNHO:
            raise ValueError("rascunho grande demais (limite de 64 KB)")
        return v


class RascunhoNfeResumoOut(BaseModel):
    id: uuid.UUID
    modelo: int
    resumo: str
    atualizado_em: datetime
    atualizado_por_email: str


class RascunhoNfeOut(RascunhoNfeResumoOut):
    dados: dict


class StatusSefazOut(BaseModel):
    em_operacao: bool
    ambiente: str
    autorizador: str
    codigo: str | None = None
    mensagem: str


class CancelarEmissaoNfeIn(BaseModel):
    # xJust do evento de cancelamento: 15 a 255 caracteres (mesmo minimo
    # validado em nfe_core.evento.build_evento_cancelamento_nfe_xml).
    justificativa: str

    @field_validator("justificativa")
    @classmethod
    def justificativa_valida(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 15:
            raise ValueError("justificativa precisa ter ao menos 15 caracteres")
        if len(v) > 255:
            raise ValueError("justificativa nao pode passar de 255 caracteres")
        return v


class ItemEmissaoNfeOut(BaseModel):
    id: uuid.UUID
    produto_id: uuid.UUID
    quantidade: Decimal
    valor_unitario: Decimal
    valor_total: Decimal
    cfop: str
    aliquota_interna_destino: Decimal | None

    model_config = {"from_attributes": True}


class EmissaoNfeOut(BaseModel):
    id: uuid.UUID
    modelo: int = 55
    cliente_id: uuid.UUID | None
    status: str
    serie: str
    numero: int
    chave_acesso: str | None
    protocolo_autorizacao: str | None
    erros: str | None
    tentativas_reemissao: int
    proxima_tentativa_em: datetime | None
    justificativa_cancelamento: str | None
    criado_em: datetime
    ambiente: str | None = None
    natureza_operacao: str = "VENDA DE MERCADORIA"
    indicador_presenca: int = 9
    modalidade_frete: int = 9
    forma_pagamento: str = "17"
    nome_pagamento: str | None = None
    cnpj_credenciadora: str | None = None
    bandeira_pagamento: str | None = None
    informacoes_complementares: str | None = None
    autorizada_em: datetime | None = None
    protocolo_cancelamento: str | None = None
    cancelada_em: datetime | None = None
    # EmissaoNfe nao tem relationship ORM com os itens (ver app/worker.py) --
    # o router preenche este campo explicitamente.
    itens: list[ItemEmissaoNfeOut] = []

    model_config = {"from_attributes": True}


class ProdutoOut(BaseModel):
    id: uuid.UUID
    codigo_interno: str
    descricao: str
    ncm: str
    cfop_padrao: str
    unidade: str
    cst_icms: str | None
    csosn_icms: str | None
    valor_unitario_padrao: Decimal | None
    eh_substituicao_tributaria: bool
    codigo_anp: str | None
    descricao_anp: str | None
    percentual_biodiesel: Decimal | None
    aliquota_ad_rem_icms: Decimal | None
    origem: int = 0
    gtin: str | None = None
    aliquota_icms: Decimal | None = None
    cst_pis: str | None = None
    aliquota_pis: Decimal | None = None
    cst_cofins: str | None = None
    aliquota_cofins: Decimal | None = None
    cest: str | None = None
    unidade_tributavel: str | None = None
    fator_unidade_tributavel: Decimal | None = None
    ativo: bool

    model_config = {"from_attributes": True}


class NotaNacionalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    papel: str
    situacao: str
    numero: str | None
    chave_acesso: str
    emitida_em: datetime | None
    competencia: date | None
    prestador_doc: str | None
    prestador_nome: str | None
    tomador_doc: str | None
    tomador_nome: str | None
    descricao: str | None
    valor_servico: Decimal | None
    valor_liquido: Decimal | None
    valor_iss: Decimal | None
    iss_retido: bool
    emitida_pelo_portal: bool
    # Conferencia com as notas do sistema (so nas emitidas).
    no_sistema: bool = False
    emissao_ref: str | None = None
    alertas: list[str] = []


class MonitorNfseStatusOut(BaseModel):
    ultima_consulta_em: datetime | None
    consultando: bool
    novas: int
    ultimo_erro: str | None
    ilegiveis: int


class NfstockIn(BaseModel):
    token: str = Field(min_length=10, max_length=2000)


class NfstockOut(BaseModel):
    """Situacao da integracao; o token nunca volta na resposta."""

    configurado: bool
    ativo_desde: datetime | None = None
    pendentes: int = 0
    enviadas: int = 0
    confirmadas: int = 0
    com_erro: int = 0


class PedidoServicoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    valor: Decimal
    descricao: str | None
    data_vencimento: date | None
    competencia: date | None
    produto: str | None
    tipo_produto: str | None
    bandeira: str | None
    codigo_autorizacao: str | None
    stone_charge_id: str | None
    cliente_id: uuid.UUID | None
    cliente_nome: str | None = None
    criada_em: datetime


class PedidoServicoAtualizarIn(BaseModel):
    cliente_id: uuid.UUID | None = None
    descricao: str | None = Field(default=None, min_length=1, max_length=2000)


class PedidosIdsIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class PedidosLoteOut(BaseModel):
    processadas: int
    puladas: int


class ConfiguracaoPedidosIn(BaseModel):
    modo_emissao: Literal["manual", "automatico"]


class ConfiguracaoPedidosOut(BaseModel):
    modo_emissao: Literal["manual", "automatico"]


class NfstockHistoricoIn(BaseModel):
    """Sem `desde`, envia todas as notas ja emitidas pela empresa."""

    desde: date | None = None


class DestinatarioEntradaIn(BaseModel):
    email: EmailStr = Field(max_length=254)


class DestinatarioEntradaOut(BaseModel):
    id: uuid.UUID
    email: str
    confirmado: bool


class ConfirmarDestinatarioIn(BaseModel):
    token: str = Field(min_length=1, max_length=64)


class EntradaConfigIn(BaseModel):
    ativa: bool
    dias_guarda: int = Field(ge=0, le=365)
    dias_pos_envio: int = Field(ge=0, le=365)


class EntradaConfigOut(BaseModel):
    ativa: bool
    dias_guarda: int
    dias_pos_envio: int


class EntradaResumoOut(BaseModel):
    coletados: int
    aguardando_prazo: int
    enviados: int
    excluidos: int
    com_erro: int
    sem_xml_completo: int


class DocumentoEntradaOut(BaseModel):
    id: uuid.UUID
    tipo: str
    chave_acesso: str
    emitente_cnpj: str | None
    emitente_nome: str | None
    valor: Decimal | None
    emitida_em: datetime | None
    cancelada: bool
    situacao_xml: str
    recebido_em: datetime
    enviado_em: datetime | None
    excluir_em: datetime | None
    excluido_em: datetime | None
    envio_erro: str | None
    ciencia_erro: str | None

    model_config = ConfigDict(from_attributes=True)


class DocumentoEntradaPaginaOut(BaseModel):
    total: int
    pagina: int
    itens: list[DocumentoEntradaOut]


class ColetaEntradaOut(BaseModel):
    tipo: str
    ultima_consulta_em: datetime | None
    proxima_consulta_em: datetime
    ultimo_erro: str | None

    model_config = ConfigDict(from_attributes=True)
