"""Construtor do XML da NF-e modelo 55 (venda de mercadoria).

Leiaute NF-e 4.00, namespace http://www.portalfiscal.inf.br/nfe. A ordem e a
obrigatoriedade de cada elemento seguem o schema oficial vigente (pacote
PL_010i v1.02, cópia em `nfe_core/schemas/`), e `validar_nfe` confere o XML
contra esse schema antes do envio -- um campo fora do lugar vira erro claro
aqui, em vez de uma rejeição 225 da SEFAZ.

O que é gerado: ide, emit (com endereço), dest (com endereço), det (prod +
ICMS + PIS + COFINS + partilha ICMSUFDest quando há DIFAL), total/ICMSTot,
transp, pag, infAdic e infRespTec. O que não é: ICMS-ST (CST 10/30/70, CSOSN
201/202/203), redução de base (CST 20), IPI, frete/seguro/desconto e grupos
IBS/CBS (opcionais no schema vigente) -- códigos não suportados são recusados
com erro, nunca emitidos pela metade.

Regra da chave de acesso (44 dígitos): cUF(2) + AAMM(4) + CNPJ(14) +
mod(2)="55" + série(3) + número(9) + tpEmis(1) + cNF(8) + DV(1, mod-11).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from lxml import etree

from nfe_core.qrcode import montar_qrcode_nfce
from nfe_core.webservices import urls_qrcode_nfce

NFE_NS = "http://www.portalfiscal.inf.br/nfe"

_SCHEMA_NFE = Path(__file__).parent / "schemas" / "PL_010i_v1.02" / "NFe" / "nfe_v4.00.xsd"

_ZERO = Decimal("0")

# ICMS (Regime Normal) suportado e o grupo de cada CST.
#   00 tributada integralmente       -> ICMS00 (modBC, vBC, pICMS, vICMS obrigatórios)
#   40/41/50 isenta/não trib./susp.  -> ICMS40 (só orig + CST)
#   51 diferimento                   -> ICMS51 (só orig + CST; valores são opcionais)
#   60 ST já retido anteriormente    -> ICMS60 (só orig + CST)
#   90 outros                        -> ICMS90 (orig + CST, valores quando há alíquota)
#   02/61 monofásico (combustíveis)  -> ICMS02/ICMS61
_CST_GRUPO = {
    "00": "ICMS00", "40": "ICMS40", "41": "ICMS40", "50": "ICMS40",
    "51": "ICMS51", "60": "ICMS60", "90": "ICMS90", "02": "ICMS02", "61": "ICMS61",
}
_CST_NAO_SUPORTADO = {
    "10": "ICMS com substituição tributária", "30": "ICMS com substituição tributária",
    "70": "ICMS com substituição tributária", "20": "ICMS com redução de base de cálculo",
    "15": "ICMS monofásico com retenção", "53": "ICMS monofásico com diferimento",
}
_CST_MONOFASICO = frozenset({"02", "61"})

# Simples Nacional (CRT 1/2): grupo de cada CSOSN suportado.
_CSOSN_GRUPO = {
    "101": "ICMSSN101", "102": "ICMSSN102", "103": "ICMSSN102", "300": "ICMSSN102",
    "400": "ICMSSN102", "500": "ICMSSN500", "900": "ICMSSN900",
}
_CSOSN_NAO_SUPORTADO = frozenset({"201", "202", "203"})

# PIS/COFINS: grupo por CST (tabela da Receita, mesmos códigos nos dois tributos).
_CST_PIS_ALIQ = frozenset({"01", "02"})
_CST_PIS_NT = frozenset({"04", "05", "06", "07", "08", "09"})
_CST_PIS_OUTR = frozenset({
    "49", "50", "51", "52", "53", "54", "55", "56", "60", "61", "62", "63", "64", "65",
    "66", "67", "70", "71", "72", "73", "74", "75", "98", "99",
})

# indPres que exigem indIntermed (operação não presencial).
_IND_PRES_COM_INTERMEDIADOR = frozenset({2, 3, 4, 9})


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _dv_mod11(chave_sem_dv: str) -> str:
    """Dígito verificador mod-11 da chave de acesso (pesos 2..9 cíclicos, da direita p/ a esquerda)."""
    pesos = (2, 3, 4, 5, 6, 7, 8, 9)
    soma = sum(int(digito) * pesos[i % len(pesos)] for i, digito in enumerate(reversed(chave_sem_dv)))
    resto = soma % 11
    return "0" if resto in (0, 1) else str(11 - resto)


def _v2(valor: Decimal | None) -> str:
    return f"{(valor or _ZERO):.2f}"


def _limpo(texto: str | None, tamanho: int) -> str:
    """Texto do XML: sem espaços nas pontas nem repetidos, cortado no limite do leiaute."""
    return re.sub(r"\s+", " ", (texto or "").strip())[:tamanho]


@dataclass
class EnderecoNfe:
    logradouro: str
    numero: str
    bairro: str
    codigo_municipio: str           # IBGE, 7 dígitos
    nome_municipio: str
    uf: str
    cep: str | None = None
    complemento: str | None = None
    telefone: str | None = None


@dataclass
class ResponsavelTecnico:
    """Empresa que desenvolve o sistema emissor (grupo infRespTec)."""
    cnpj: str
    contato: str
    email: str
    telefone: str


@dataclass
class NfeItemData:
    n_item: int
    c_prod: str
    descricao: str
    ncm: str
    cfop: str
    unidade: str
    quantidade: Decimal
    valor_unitario: Decimal
    valor_total: Decimal
    # ICMS: exatamente um dos dois -- CST no Regime Normal (CRT=3), CSOSN no
    # Simples Nacional (CRT=1/2). Usar o campo errado pro regime é rejeitado.
    cst_icms: str | None
    csosn_icms: str | None
    base_icms: Decimal | None
    valor_icms: Decimal | None
    # Partilha ICMS interestadual (EC 87/2015) -- só quando a UF do
    # destinatário difere da UF do emitente E o destinatário não tem IE.
    valor_icms_uf_remetente: Decimal | None
    valor_icms_uf_destino: Decimal | None
    valor_fcp: Decimal | None
    # Combustíveis (todos opcionais; produto comum deixa tudo None).
    codigo_anp: str | None = None
    descricao_anp: str | None = None
    uf_consumo: str | None = None
    percentual_biodiesel: Decimal | None = None
    aliquota_ad_rem_icms: Decimal | None = None
    valor_icms_mono: Decimal | None = None
    # Origem da mercadoria (orig): 0 nacional; 1/2 estrangeira; 3-8 conforme tabela.
    origem: int = 0
    # GTIN (código de barras); sem ele o leiaute exige o literal "SEM GTIN".
    gtin: str | None = None
    # Alíquotas do ICMS que o XML exige junto dos valores.
    aliquota_icms: Decimal | None = None
    aliquota_interestadual: Decimal | None = None
    aliquota_interna_destino: Decimal | None = None
    # Crédito do Simples Nacional (CSOSN 101).
    aliquota_credito_sn: Decimal | None = None
    valor_credito_sn: Decimal | None = None
    # PIS e COFINS (CST da tabela da Receita; alíquota em %).
    cst_pis: str = "49"
    aliquota_pis: Decimal | None = None
    valor_pis: Decimal | None = None
    cst_cofins: str = "49"
    aliquota_cofins: Decimal | None = None
    valor_cofins: Decimal | None = None
    # CEST (7 dígitos): mercadoria sujeita a ST/antecipação ou monofásico (ex.: GLP 0601100).
    cest: str | None = None
    # Unidade de tributação diferente da comercial (ex.: botijão vendido em UN,
    # tributado em KG). Sem ela, uTrib/qTrib repetem uCom/qCom. No ICMS
    # monofásico a base (qBCMono*) é a quantidade tributável.
    unidade_tributavel: str | None = None
    quantidade_tributavel: Decimal | None = None


@dataclass
class NfeData:
    # Ambiente/controle
    tp_amb: int                    # 1=produção, 2=homologação
    c_uf_emit: str                 # código IBGE (2 dígitos) da UF do emitente
    dh_emi: datetime
    serie: str
    numero: int

    # Emitente
    emit_cnpj: str
    emit_ie: str
    emit_crt: int                  # 1=SN, 2=SN excesso sublimite, 3=Regime Normal
    emit_uf: str                   # sigla (ex.: "PA")

    # Destinatário
    dest_cpf_cnpj: str
    dest_nome: str
    dest_uf: str
    dest_ie: str | None             # None => não contribuinte de ICMS (indIEDest=9)

    itens: list[NfeItemData]

    emit_razao_social: str = ""
    emit_endereco: EnderecoNfe | None = None
    emit_nome_fantasia: str | None = None
    dest_endereco: EnderecoNfe | None = None
    dest_email: str | None = None

    nat_op: str = "VENDA DE MERCADORIA"
    # indPres: 1 presencial, 2 internet, 3 teleatendimento, 4 entrega em
    # domicílio (NFC-e), 5 presencial fora do estabelecimento, 9 outros.
    ind_pres: int = 9
    # modFrete: 0 emitente, 1 destinatário, 2 terceiros, 3/4 próprio, 9 sem frete.
    mod_frete: int = 9
    # tPag (tabela de meios de pagamento): 01 dinheiro, 03 crédito, 04 débito,
    # 15 boleto, 17 PIX, 99 outros...
    forma_pagamento: str = "99"
    # Forma cadastrada: o nome vira o xPag do tPag 99; CNPJ da credenciadora e
    # bandeira (tBand) do cartão saem no <card> quando vierem juntos.
    pag_nome: str | None = None
    pag_cnpj_credenciadora: str | None = None
    pag_bandeira: str | None = None
    informacoes_complementares: str | None = None
    responsavel_tecnico: ResponsavelTecnico | None = field(default=None)

    # 55 = NF-e, 65 = NFC-e (venda presencial ao consumidor final). Na NFC-e o
    # destinatário é opcional (dest_cpf_cnpj vazio = consumidor não
    # identificado), não há endereço obrigatório e o QR Code exige o CSC.
    modelo: int = 55
    id_csc: str | None = None
    csc: str | None = None


def _el(parent: etree._Element, tag: str, text: str | None = None) -> etree._Element:
    node = etree.SubElement(parent, f"{{{NFE_NS}}}{tag}")
    if text is not None:
        node.text = text
    return node


def _gerar_c_nf(data: NfeData) -> str:
    """Código numérico (cNF) determinístico derivado de série+número.

    Precisa ser estável entre retentativas (a chave entra na idempotência do
    worker); derivar de série+número garante isso sem coluna extra."""
    base = f"{_digits(data.serie)}{data.numero}".zfill(8)
    return base[-8:]


def chave_de_acesso(data: NfeData, c_nf: str) -> str:
    """Monta a chave de acesso de 44 dígitos (algoritmo padrão das NTs da NF-e)."""
    uf = _digits(data.c_uf_emit)
    if len(uf) != 2:
        raise ValueError(
            f"código IBGE da UF do emitente inválido: '{data.c_uf_emit}' tem {len(uf)} "
            "dígitos, precisa ter exatamente 2"
        )
    cnpj = _digits(data.emit_cnpj)
    if len(cnpj) != 14:
        raise ValueError(
            f"CNPJ do emitente inválido: '{data.emit_cnpj}' tem {len(cnpj)} dígitos, "
            "precisa ter exatamente 14"
        )
    c_nf_digitos = _digits(c_nf)
    if len(c_nf_digitos) != 8:
        raise ValueError(
            f"código numérico (cNF) inválido: '{c_nf}' tem {len(c_nf_digitos)} dígitos, "
            "precisa ter exatamente 8"
        )

    aamm = data.dh_emi.strftime("%y%m")
    serie = _digits(data.serie).zfill(3)
    numero = str(data.numero).zfill(9)
    tp_emis = "1"  # emissão normal -- sem contingência

    chave_sem_dv = f"{uf}{aamm}{cnpj}{data.modelo}{serie}{numero}{tp_emis}{c_nf_digitos}"
    return chave_sem_dv + _dv_mod11(chave_sem_dv)


def _add_comb(prod: etree._Element, item: NfeItemData) -> None:
    """Grupo <comb>: último filho de <prod>, só para item com código ANP.

    Ordem no XSD: cProdANP, descANP, ..., UFCons, ..., pBio -- pBio vem
    DEPOIS de UFCons. Os demais filhos opcionais do grupo não são emitidos.
    """
    codigo = (item.codigo_anp or "").strip()
    if not codigo:
        return
    if not re.fullmatch(r"[0-9]{9}", codigo):
        raise ValueError(
            f"item {item.n_item}: codigo_anp inválido: '{item.codigo_anp}', precisa ter "
            "exatamente 9 dígitos (cProdANP)"
        )
    descricao = (item.descricao_anp or "").strip()
    if not descricao:
        raise ValueError(
            f"item {item.n_item}: codigo_anp informado sem descricao_anp -- descANP é "
            "obrigatória no grupo <comb>"
        )
    if not 2 <= len(descricao) <= 95:
        raise ValueError(
            f"item {item.n_item}: descricao_anp inválida: tem {len(descricao)} caracteres, "
            "descANP precisa ter de 2 a 95"
        )
    uf_cons = (item.uf_consumo or "").strip().upper()
    if not uf_cons:
        raise ValueError(
            f"item {item.n_item}: codigo_anp informado sem uf_consumo -- UFCons é "
            "obrigatória no grupo <comb>"
        )
    if not re.fullmatch(r"[A-Z]{2}", uf_cons):
        raise ValueError(
            f"item {item.n_item}: uf_consumo inválida: '{item.uf_consumo}', precisa ser "
            "a sigla da UF com 2 letras"
        )
    if item.percentual_biodiesel is not None and item.percentual_biodiesel <= 0:
        # pBio é "maior que zero" no XSD: 0.0000 seria rejeitado pelo schema.
        raise ValueError(
            f"item {item.n_item}: percentual_biodiesel precisa ser maior que zero quando "
            f"informado (recebido {item.percentual_biodiesel}); omita se não se aplica"
        )

    comb = _el(prod, "comb")
    _el(comb, "cProdANP", codigo)
    _el(comb, "descANP", descricao)
    _el(comb, "UFCons", uf_cons)
    if item.percentual_biodiesel is not None:
        _el(comb, "pBio", f"{item.percentual_biodiesel:.4f}")


def _add_icms_monofasico(grupo: etree._Element, item: NfeItemData, cst: str) -> None:
    """Completa ICMS02/ICMS61 (orig e CST já emitidos).

    No XSD os campos de 61 são os de 02 com sufixo "Ret" (já retido
    anteriormente). Formatos: qBC* até 4 casas, adRem* inteiro ou 2-4 casas
    ("1.2" é inválido, "1.2000" vale) e v* exatamente 2 casas.
    """
    if not (item.codigo_anp or "").strip():
        # SEFAZ rejeita monofásico em produto fora da tabela ANP (rejeição 959).
        raise ValueError(
            f"item {item.n_item}: CST {cst} (ICMS monofásico) exige codigo_anp no item -- "
            "a SEFAZ rejeita monofásico em produto fora da tabela ANP"
        )
    for campo in ("base_icms", "valor_icms"):
        if getattr(item, campo) is not None:
            raise ValueError(
                f"item {item.n_item}: CST {cst} (ICMS monofásico) não tem vBC/vICMS, mas "
                f"{campo} veio preenchido -- não calcule ICMS normal para este item"
            )
    if any(
        v is not None for v in (item.valor_fcp, item.valor_icms_uf_destino, item.valor_icms_uf_remetente)
    ):
        raise ValueError(
            f"item {item.n_item}: CST {cst} (ICMS monofásico) não admite valores de partilha "
            "do ICMS (DIFAL/ICMSUFDest)"
        )
    if item.aliquota_ad_rem_icms is None or item.valor_icms_mono is None:
        raise ValueError(
            f"item {item.n_item}: CST {cst} (ICMS monofásico) exige aliquota_ad_rem_icms e "
            "valor_icms_mono preenchidos"
        )

    sufixo = "Ret" if cst == "61" else ""
    _el(grupo, f"qBCMono{sufixo}", f"{_quantidade_tributavel(item):.4f}")
    _el(grupo, f"adRemICMS{sufixo}", f"{item.aliquota_ad_rem_icms:.4f}")
    _el(grupo, f"vICMSMono{sufixo}", f"{item.valor_icms_mono:.2f}")




def _add_icms(imposto: etree._Element, item: NfeItemData) -> str | None:
    """Grupo ICMS do item. Devolve o CST quando é monofásico (02/61), senão None.

    Só emite vBC/pICMS/vICMS nos grupos que os têm; nos demais (40, 51, 60,
    102...) o cálculo pode ter preenchido base/valor, mas eles não vão para o
    XML -- e por isso também não entram no total (ver `_totais`)."""
    if item.cst_icms is not None and item.csosn_icms is not None:
        raise ValueError(
            "item não pode ter CST e CSOSN de ICMS ao mesmo tempo (CST é do Regime "
            "Normal, CSOSN é do Simples Nacional)"
        )
    if item.cst_icms is None and item.csosn_icms is None:
        raise ValueError(
            "item de ICMS precisa de CST ou CSOSN informado (CST pro Regime Normal, "
            "CSOSN pro Simples Nacional)"
        )
    if not 0 <= item.origem <= 8:
        raise ValueError(f"item {item.n_item}: origem da mercadoria inválida: {item.origem} (vai de 0 a 8)")

    icms = _el(imposto, "ICMS")
    orig = str(item.origem)

    if item.cst_icms is not None:
        cst = _digits(item.cst_icms)
        # zfill silencioso esconderia um código incompleto -- erra alto.
        if len(cst) != 2:
            raise ValueError(
                f"CST de ICMS inválido: '{item.cst_icms}' tem {len(cst)} dígitos, "
                "precisa ter exatamente 2"
            )
        if cst in _CST_NAO_SUPORTADO:
            raise ValueError(
                f"item {item.n_item}: CST {cst} ({_CST_NAO_SUPORTADO[cst]}) ainda não é "
                "suportado -- recusado para não emitir XML fiscalmente errado"
            )
        if cst not in _CST_GRUPO:
            raise ValueError(f"item {item.n_item}: CST de ICMS desconhecido: {cst}")
        grupo = _el(icms, _CST_GRUPO[cst])
        _el(grupo, "orig", orig)
        _el(grupo, "CST", cst)
        if cst in _CST_MONOFASICO:
            _add_icms_monofasico(grupo, item, cst)
            return cst
        if cst == "00":
            if item.aliquota_icms is None or item.valor_icms is None:
                raise ValueError(
                    f"item {item.n_item}: CST 00 exige a alíquota do ICMS (cadastre a alíquota "
                    "interna no produto)"
                )
            _icms_tributado(grupo, item)
        elif cst == "90" and item.aliquota_icms is not None and item.valor_icms is not None:
            _icms_tributado(grupo, item)
        return None

    csosn = _digits(item.csosn_icms)
    if len(csosn) != 3:
        raise ValueError(
            f"CSOSN inválido: '{item.csosn_icms}' tem {len(csosn)} dígitos, "
            "precisa ter exatamente 3"
        )
    if csosn in _CSOSN_NAO_SUPORTADO:
        raise ValueError(
            f"item {item.n_item}: CSOSN {csosn} (com substituição tributária) ainda não é "
            "suportado -- recusado para não emitir XML fiscalmente errado"
        )
    if csosn not in _CSOSN_GRUPO:
        raise ValueError(f"item {item.n_item}: CSOSN desconhecido: {csosn}")
    grupo = _el(icms, _CSOSN_GRUPO[csosn])
    _el(grupo, "orig", orig)
    _el(grupo, "CSOSN", csosn)
    if csosn == "101":
        if item.aliquota_credito_sn is None or item.valor_credito_sn is None:
            raise ValueError(
                f"item {item.n_item}: CSOSN 101 exige a alíquota de crédito do Simples "
                "Nacional (cadastre na configuração da empresa)"
            )
        _el(grupo, "pCredSN", f"{item.aliquota_credito_sn:.4f}")
        _el(grupo, "vCredICMSSN", _v2(item.valor_credito_sn))
    elif csosn == "900" and item.aliquota_icms is not None and item.valor_icms is not None:
        _icms_tributado(grupo, item)
    return None


def _icms_tributado(grupo: etree._Element, item: NfeItemData) -> None:
    _el(grupo, "modBC", "3")                   # 3 = valor da operação
    _el(grupo, "vBC", _v2(item.base_icms))
    _el(grupo, "pICMS", f"{item.aliquota_icms:.4f}")
    _el(grupo, "vICMS", _v2(item.valor_icms))


def _icms_destacado(item: NfeItemData) -> bool:
    """vBC/vICMS saem no XML (e por isso entram no ICMSTot)?"""
    cst = _digits(item.cst_icms) if item.cst_icms else None
    csosn = _digits(item.csosn_icms) if item.csosn_icms else None
    if cst == "00":
        return True
    if cst == "90" or csosn == "900":
        return item.aliquota_icms is not None and item.valor_icms is not None
    return False


def _add_pis_cofins(imposto: etree._Element, item: NfeItemData, tributo: str) -> None:
    cst = _digits(getattr(item, f"cst_{tributo.lower()}"))
    aliquota = getattr(item, f"aliquota_{tributo.lower()}")
    valor = getattr(item, f"valor_{tributo.lower()}")
    raiz = _el(imposto, tributo)
    if cst in _CST_PIS_ALIQ:
        if aliquota is None:
            raise ValueError(f"item {item.n_item}: {tributo} CST {cst} exige a alíquota do {tributo}")
        grupo = _el(raiz, f"{tributo}Aliq")
        _el(grupo, "CST", cst)
        _el(grupo, "vBC", _v2(item.valor_total))
        _el(grupo, f"p{tributo}", f"{aliquota:.4f}")
        _el(grupo, f"v{tributo}", _v2(valor))
    elif cst in _CST_PIS_NT:
        _el(_el(raiz, f"{tributo}NT"), "CST", cst)
    elif cst in _CST_PIS_OUTR:
        grupo = _el(raiz, f"{tributo}Outr")
        _el(grupo, "CST", cst)
        _el(grupo, "vBC", _v2(item.valor_total if aliquota else _ZERO))
        _el(grupo, f"p{tributo}", f"{(aliquota or _ZERO):.4f}")
        _el(grupo, f"v{tributo}", _v2(valor))
    else:
        raise ValueError(f"item {item.n_item}: CST de {tributo} inválido: '{cst}'")


def _valor_tributo(item: NfeItemData, tributo: str) -> Decimal:
    """Valor de PIS/COFINS que efetivamente sai no XML (NT não tem valor)."""
    cst = _digits(getattr(item, f"cst_{tributo.lower()}"))
    if cst in _CST_PIS_NT:
        return _ZERO
    return getattr(item, f"valor_{tributo.lower()}") or _ZERO


def _quantidade_tributavel(item: NfeItemData) -> Decimal:
    if item.unidade_tributavel is None:
        return item.quantidade
    if item.quantidade_tributavel is None or item.quantidade_tributavel <= 0:
        raise ValueError(
            f"item {item.n_item}: unidade tributável {item.unidade_tributavel} exige "
            "quantidade_tributavel positiva"
        )
    return item.quantidade_tributavel


def _cest(item: NfeItemData) -> str | None:
    if not (item.cest or "").strip():
        return None
    cest = _digits(item.cest)
    if len(cest) != 7:
        raise ValueError(f"item {item.n_item}: CEST '{item.cest}' precisa ter exatamente 7 dígitos")
    return cest


def _add_det(inf: etree._Element, item: NfeItemData, difal: bool) -> None:
    """`difal`: interestadual E destinatário não contribuinte -- único caso em
    que o grupo ICMSUFDest (partilha EC 87/2015) existe. Item de ICMS
    monofásico (CST 02/61) nunca tem ICMSUFDest, mesmo com `difal`."""
    det = _el(inf, "det")
    det.set("nItem", str(item.n_item))

    gtin = _digits(item.gtin) or "SEM GTIN"
    prod = _el(det, "prod")
    _el(prod, "cProd", _limpo(item.c_prod, 60))
    _el(prod, "cEAN", gtin)
    _el(prod, "xProd", _limpo(item.descricao, 120))
    _el(prod, "NCM", _digits(item.ncm))
    cest = _cest(item)
    if cest:
        _el(prod, "CEST", cest)
    _el(prod, "CFOP", _digits(item.cfop))
    _el(prod, "uCom", _limpo(item.unidade, 6))
    _el(prod, "qCom", f"{item.quantidade:.4f}")
    _el(prod, "vUnCom", f"{item.valor_unitario:.4f}")
    _el(prod, "vProd", _v2(item.valor_total))
    _el(prod, "cEANTrib", gtin)
    q_trib = _quantidade_tributavel(item)
    if item.unidade_tributavel is None:
        _el(prod, "uTrib", _limpo(item.unidade, 6))
        _el(prod, "qTrib", f"{item.quantidade:.4f}")
        _el(prod, "vUnTrib", f"{item.valor_unitario:.4f}")
    else:
        _el(prod, "uTrib", _limpo(item.unidade_tributavel, 6))
        _el(prod, "qTrib", f"{q_trib:.4f}")
        _el(prod, "vUnTrib", f"{(item.valor_total / q_trib).quantize(Decimal('1E-10'))}")
    _el(prod, "indTot", "1")                   # 1 = compõe o valor total da NF-e
    _add_comb(prod, item)

    imposto = _el(det, "imposto")
    monofasico = _add_icms(imposto, item)
    _add_pis_cofins(imposto, item, "PIS")
    _add_pis_cofins(imposto, item, "COFINS")

    if monofasico:
        # Venda interestadual p/ não contribuinte com CST 61 (NT 2023.001) é
        # válida e não tem ICMSUFDest.
        return

    tem_partilha = any(
        v is not None for v in (item.valor_fcp, item.valor_icms_uf_destino, item.valor_icms_uf_remetente)
    )
    if tem_partilha and not difal:
        raise ValueError(
            f"item {item.n_item} tem valores de partilha do ICMS (DIFAL/ICMSUFDest), mas a "
            "operacao nao e interestadual para nao contribuinte -- partilha so se aplica a "
            "destinatario sem IE em venda interestadual"
        )
    if difal and not tem_partilha:
        raise ValueError(
            f"item {item.n_item}: operacao interestadual para nao contribuinte exige os "
            "valores de partilha do ICMS (DIFAL/ICMSUFDest), mas valor_icms_uf_destino, "
            "valor_icms_uf_remetente e valor_fcp estao todos vazios"
        )
    if tem_partilha:
        if item.aliquota_interestadual is None or item.aliquota_interna_destino is None:
            raise ValueError(
                f"item {item.n_item}: a partilha do ICMS exige a alíquota interestadual e a "
                "alíquota interna do destino"
            )
        uf_dest = _el(imposto, "ICMSUFDest")
        _el(uf_dest, "vBCUFDest", _v2(item.base_icms))
        _el(uf_dest, "pFCPUFDest", "0.0000")
        _el(uf_dest, "pICMSUFDest", f"{item.aliquota_interna_destino:.4f}")
        _el(uf_dest, "pICMSInter", f"{item.aliquota_interestadual:.2f}")
        _el(uf_dest, "pICMSInterPart", "100.0000")   # partilha integral ao destino desde 2019
        _el(uf_dest, "vFCPUFDest", _v2(item.valor_fcp))
        _el(uf_dest, "vICMSUFDest", _v2(item.valor_icms_uf_destino))
        _el(uf_dest, "vICMSUFRemet", _v2(item.valor_icms_uf_remetente))


def _add_endereco(pai: etree._Element, tag: str, endereco: EnderecoNfe, emitente: bool) -> None:
    ender = _el(pai, tag)
    _el(ender, "xLgr", _limpo(endereco.logradouro, 60))
    _el(ender, "nro", _limpo(endereco.numero, 60) or "S/N")
    if (endereco.complemento or "").strip():
        _el(ender, "xCpl", _limpo(endereco.complemento, 60))
    _el(ender, "xBairro", _limpo(endereco.bairro, 60))
    _el(ender, "cMun", _digits(endereco.codigo_municipio))
    _el(ender, "xMun", _limpo(endereco.nome_municipio, 60))
    _el(ender, "UF", endereco.uf.strip().upper())
    cep = _digits(endereco.cep)
    if emitente or cep:
        _el(ender, "CEP", cep)
    _el(ender, "cPais", "1058")
    _el(ender, "xPais", "BRASIL")
    fone = _digits(endereco.telefone)
    if 6 <= len(fone) <= 14:
        _el(ender, "fone", fone)


def _totais(inf: etree._Element, itens: list[NfeItemData]) -> Decimal:
    v_bc = sum((i.base_icms or _ZERO for i in itens if _icms_destacado(i)), _ZERO)
    v_icms = sum((i.valor_icms or _ZERO for i in itens if _icms_destacado(i)), _ZERO)
    v_prod = sum((i.valor_total for i in itens), _ZERO)
    v_pis = sum((_valor_tributo(i, "PIS") for i in itens), _ZERO)
    v_cofins = sum((_valor_tributo(i, "COFINS") for i in itens), _ZERO)
    partilha = [i for i in itens if i.valor_icms_uf_destino is not None]
    mono = [i for i in itens if _digits(i.cst_icms) == "02"]
    mono_ret = [i for i in itens if _digits(i.cst_icms) == "61"]
    v_nf = v_prod  # sem frete, seguro, desconto, IPI ou ST nesta versão

    tot = _el(_el(inf, "total"), "ICMSTot")
    _el(tot, "vBC", _v2(v_bc))
    _el(tot, "vICMS", _v2(v_icms))
    _el(tot, "vICMSDeson", "0.00")
    if partilha:
        _el(tot, "vFCPUFDest", _v2(sum((i.valor_fcp or _ZERO for i in partilha), _ZERO)))
        _el(tot, "vICMSUFDest", _v2(sum((i.valor_icms_uf_destino for i in partilha), _ZERO)))
        _el(tot, "vICMSUFRemet", _v2(sum((i.valor_icms_uf_remetente or _ZERO for i in partilha), _ZERO)))
    _el(tot, "vFCP", "0.00")
    _el(tot, "vBCST", "0.00")
    _el(tot, "vST", "0.00")
    _el(tot, "vFCPST", "0.00")
    _el(tot, "vFCPSTRet", "0.00")
    if mono:
        _el(tot, "qBCMono", _v2(sum((_quantidade_tributavel(i) for i in mono), _ZERO)))
        _el(tot, "vICMSMono", _v2(sum((i.valor_icms_mono or _ZERO for i in mono), _ZERO)))
    if mono_ret:
        _el(tot, "qBCMonoRet", _v2(sum((_quantidade_tributavel(i) for i in mono_ret), _ZERO)))
        _el(tot, "vICMSMonoRet", _v2(sum((i.valor_icms_mono or _ZERO for i in mono_ret), _ZERO)))
    _el(tot, "vProd", _v2(v_prod))
    for campo in ("vFrete", "vSeg", "vDesc", "vII", "vIPI", "vIPIDevol"):
        _el(tot, campo, "0.00")
    _el(tot, "vPIS", _v2(v_pis))
    _el(tot, "vCOFINS", _v2(v_cofins))
    _el(tot, "vOutro", "0.00")
    _el(tot, "vNF", _v2(v_nf))
    return v_nf


def build_nfe_xml(data: NfeData) -> bytes:
    """Monta o XML da NF-e (sem assinatura). Retorna bytes UTF-8."""
    emit_doc = _digits(data.emit_cnpj)
    if len(emit_doc) != 14:
        raise ValueError(
            f"CNPJ do emitente inválido: '{data.emit_cnpj}' tem {len(emit_doc)} dígitos, "
            "precisa ter exatamente 14"
        )
    if data.modelo not in (55, 65):
        raise ValueError(f"modelo de nota inválido: {data.modelo} (55 = NF-e, 65 = NFC-e)")
    nfce = data.modelo == 65
    dest_doc = _digits(data.dest_cpf_cnpj)
    if nfce and not dest_doc:
        pass  # consumidor não identificado
    elif len(dest_doc) not in (11, 14):
        raise ValueError(
            f"CPF/CNPJ do destinatário inválido: '{data.dest_cpf_cnpj}' tem "
            f"{len(dest_doc)} dígitos, precisa ter 11 (CPF) ou 14 (CNPJ)"
        )
    if not data.itens:
        raise ValueError("NF-e precisa de ao menos um item")
    if data.dh_emi.tzinfo is None:
        # dhEmi exige offset UTC (ex.: -03:00); naive geraria a tag sem fuso.
        raise ValueError("dh_emi precisa ter timezone (nao pode ser naive)")
    if data.emit_endereco is None or not data.emit_razao_social.strip():
        raise ValueError(
            "razão social e endereço completo do emitente são obrigatórios na NF-e "
            "(preencha nas configurações da empresa)"
        )
    if data.dest_endereco is None and not nfce:
        raise ValueError(
            "endereço completo do destinatário é obrigatório na NF-e (preencha no cadastro do cliente)"
        )

    c_nf = _gerar_c_nf(data)
    chave = chave_de_acesso(data, c_nf=c_nf)
    interestadual = data.emit_uf.strip().upper() != data.dest_uf.strip().upper()
    # Mesmo predicado do indIEDest abaixo: sem IE => não contribuinte. Ele
    # decide indFinal e se há DIFAL (ICMSUFDest) -- espelha o gate de
    # app/adapters/icms.py (calcular_icms_item), pra XML e cálculo concordarem.
    dest_ie = (data.dest_ie or "").strip() or None
    dest_contribuinte = dest_ie is not None
    difal = interestadual and not dest_contribuinte
    if nfce:
        if interestadual:
            raise ValueError("NFC-e é só para venda dentro do estado; para outro estado emita NF-e (modelo 55)")
        if dest_contribuinte:
            raise ValueError("NFC-e é para consumidor final: destinatário com inscrição estadual exige NF-e")
        # QR Code calculado antes, para falhar cedo se faltar o CSC.
        url_qrcode, url_chave = urls_qrcode_nfce(data.emit_uf, "producao" if data.tp_amb == 1 else "homologacao")
        qrcode = montar_qrcode_nfce(url_qrcode, chave, data.tp_amb, data.id_csc or "", data.csc or "")

    root = etree.Element(f"{{{NFE_NS}}}NFe", nsmap={None: NFE_NS})
    inf = etree.SubElement(root, f"{{{NFE_NS}}}infNFe", versao="4.00")
    inf.set("Id", f"NFe{chave}")

    ide = _el(inf, "ide")
    _el(ide, "cUF", _digits(data.c_uf_emit).zfill(2))
    _el(ide, "cNF", c_nf)
    _el(ide, "natOp", _limpo(data.nat_op, 60) or "VENDA DE MERCADORIA")
    _el(ide, "mod", str(data.modelo))
    _el(ide, "serie", str(int(_digits(data.serie) or "1")))
    _el(ide, "nNF", str(data.numero))
    _el(ide, "dhEmi", data.dh_emi.isoformat(timespec="seconds"))
    _el(ide, "tpNF", "1")                      # 1 = saída
    _el(ide, "idDest", "2" if interestadual else "1")
    _el(ide, "cMunFG", _digits(data.emit_endereco.codigo_municipio))
    _el(ide, "tpImp", "4" if nfce else "1")    # 1 = DANFE retrato, 4 = DANFE NFC-e
    _el(ide, "tpEmis", "1")                    # 1 = emissão normal
    _el(ide, "cDV", chave[-1])
    _el(ide, "tpAmb", str(data.tp_amb))
    _el(ide, "finNFe", "1")                    # 1 = NF-e normal
    # indFinal: 1 = consumidor final, 0 = normal. SIMPLIFICAÇÃO: derivado só
    # de ter IE -- ver docstring de app/adapters/icms.py.
    _el(ide, "indFinal", "0" if dest_contribuinte else "1")
    _el(ide, "indPres", str(data.ind_pres))
    if data.ind_pres in _IND_PRES_COM_INTERMEDIADOR:
        _el(ide, "indIntermed", "0")           # 0 = sem intermediador (site/plataforma de terceiros)
    _el(ide, "procEmi", "0")                   # 0 = emissão própria do contribuinte
    _el(ide, "verProc", "NotaFiscal 1.0")

    emit = _el(inf, "emit")
    _el(emit, "CNPJ", emit_doc)
    _el(emit, "xNome", _limpo(data.emit_razao_social, 60))
    if (data.emit_nome_fantasia or "").strip():
        _el(emit, "xFant", _limpo(data.emit_nome_fantasia, 60))
    _add_endereco(emit, "enderEmit", data.emit_endereco, emitente=True)
    emit_ie = _digits(data.emit_ie)
    if not emit_ie:
        raise ValueError("inscrição estadual do emitente é obrigatória para emitir NF-e")
    _el(emit, "IE", emit_ie)
    _el(emit, "CRT", str(data.emit_crt))

    if dest_doc:
        dest = _el(inf, "dest")
        _el(dest, "CPF" if len(dest_doc) == 11 else "CNPJ", dest_doc)
        # Homologação exige este texto no nome do destinatário (regra da SEFAZ).
        nome_dest = (
            "NF-E EMITIDA EM AMBIENTE DE HOMOLOGACAO - SEM VALOR FISCAL"
            if data.tp_amb == 2 else _limpo(data.dest_nome, 60)
        )
        if nome_dest:
            _el(dest, "xNome", nome_dest)
        if data.dest_endereco is not None:
            _add_endereco(dest, "enderDest", data.dest_endereco, emitente=False)
        if dest_contribuinte:
            _el(dest, "indIEDest", "1")            # 1 = contribuinte de ICMS
            _el(dest, "IE", _digits(dest_ie))
        else:
            _el(dest, "indIEDest", "9")            # 9 = não contribuinte
        if (data.dest_email or "").strip():
            _el(dest, "email", _limpo(data.dest_email, 60))

    itens = list(data.itens)
    if nfce and data.tp_amb == 2:
        # Regra da NFC-e em homologação: o 1º item leva este texto (rejeição 373).
        itens[0] = replace(itens[0], descricao="NOTA FISCAL EMITIDA EM AMBIENTE DE HOMOLOGACAO - SEM VALOR FISCAL")
    for item in itens:
        _add_det(inf, item, difal)

    v_nf = _totais(inf, data.itens)

    transp = _el(inf, "transp")
    _el(transp, "modFrete", str(data.mod_frete))

    pag = _el(inf, "pag")
    det_pag = _el(pag, "detPag")
    forma = _digits(data.forma_pagamento).zfill(2)
    _el(det_pag, "tPag", forma)
    if forma == "99":
        _el(det_pag, "xPag", _limpo(data.pag_nome, 60) or "Outros")   # obrigatório quando tPag=99
    _el(det_pag, "vPag", _v2(v_nf))
    if forma in ("03", "04"):
        # Rejeição 391: crédito/débito exigem o grupo <card>. Com CNPJ da
        # credenciadora e bandeira cadastrados vai integrado (1); sem eles,
        # tpIntegra=2 (não integrado) dispensa os dois.
        card = _el(det_pag, "card")
        if data.pag_cnpj_credenciadora and data.pag_bandeira:
            _el(card, "tpIntegra", "1")
            _el(card, "CNPJ", _digits(data.pag_cnpj_credenciadora))
            _el(card, "tBand", data.pag_bandeira)
        else:
            _el(card, "tpIntegra", "2")

    if (data.informacoes_complementares or "").strip():
        _el(_el(inf, "infAdic"), "infCpl", _limpo(data.informacoes_complementares, 5000))

    if data.responsavel_tecnico is not None:
        resp = _el(inf, "infRespTec")
        _el(resp, "CNPJ", _digits(data.responsavel_tecnico.cnpj))
        _el(resp, "xContato", _limpo(data.responsavel_tecnico.contato, 60))
        _el(resp, "email", _limpo(data.responsavel_tecnico.email, 60))
        _el(resp, "fone", _digits(data.responsavel_tecnico.telefone))

    if nfce:
        # infNFeSupl fica fora do infNFe (não entra na assinatura), antes da Signature.
        supl = _el(root, "infNFeSupl")
        _el(supl, "qrCode", qrcode)
        _el(supl, "urlChave", url_chave)

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


@lru_cache(maxsize=1)
def _schema_nfe() -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(_SCHEMA_NFE)))


def validar_nfe(xml_assinado: bytes) -> list[str]:
    """Erros do XML (assinado) contra o schema oficial; lista vazia = válido.

    Cada erro sai como "linha N: mensagem", com o nome do campo -- é o mesmo
    teste que a SEFAZ faz na entrada (rejeição 225), feito antes do envio."""
    schema = _schema_nfe()
    documento = etree.fromstring(xml_assinado)
    if schema.validate(documento):
        return []
    return [f"linha {erro.line}: {erro.message}" for erro in schema.error_log]
