import csv
import io
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import openpyxl

# Cada coluna logica aceita mais de um cabecalho porque a Stone mudou o
# layout do relatorio de vendas (nov/2026): "STONE ID" virou "IDENTIFICADOR
# DA COBRANCA", "DATA DA VENDA" virou "DATA DA AUTORIZACAO" e "PRODUTO"
# virou "FORMA DE PAGAMENTO". O layout antigo continua aceito porque
# planilhas ja baixadas seguem sendo reprocessadas (ver
# scripts/preencher_dados_stone_xlsx.py). A ordem e a de preferencia.
COLUNAS_OBRIGATORIAS: dict[str, tuple[str, ...]] = {
    "stone_id": ("IDENTIFICADOR DA COBRANCA", "STONE ID"),
    "data_da_venda": ("DATA DA AUTORIZACAO", "DATA DA VENDA"),
    "produto": ("FORMA DE PAGAMENTO", "PRODUTO"),
    # VALOR BRUTO ATUALIZADO = bruto - estornado, e so existe no layout
    # novo. E ele que vale pra nota: emitir pelo bruto numa venda
    # parcialmente estornada declararia faturamento que nao entrou.
    "valor": ("VALOR BRUTO ATUALIZADO", "VALOR BRUTO"),
    "bandeira": ("BANDEIRA",),
    "ultimo_status": ("ULTIMO STATUS",),
    "data_ultimo_status": ("DATA DO ULTIMO STATUS",),
}

STATUS_APROVADO = "Aprovada"

# .xlsx e um zip; o relatorio em CSV vem como texto puro.
ASSINATURA_XLSX = b"PK\x03\x04"

# A Stone exporta com ponto-e-virgula, mas o separador e detectado pelo
# cabecalho pra nao depender disso.
SEPARADORES_CSV = (";", ",", "\t")

FORMATOS_DATA = ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y")


class CabecalhoInvalidoError(ValueError):
    """Arquivo nao e uma planilha legivel, ou falta coluna obrigatoria no cabecalho."""


@dataclass
class NotaCandidata:
    stone_charge_id: str
    # So o layout novo tem: o E2E do Pix, que era o que o layout antigo
    # gravava como STONE ID. None em cartao e no layout antigo.
    stone_transacao_id: str | None
    data_da_venda: datetime
    data_vencimento: date
    data_ultimo_status: datetime
    valor: Decimal
    produto: str
    tipo_produto: str
    bandeira: str | None
    codigo_autorizacao: str | None


@dataclass
class ResultadoParse:
    notas: list[NotaCandidata]
    ignoradas: dict[str, int] = field(
        default_factory=lambda: {
            "status_nao_aprovado": 0, "totalmente_estornada": 0, "linha_invalida": 0,
        }
    )


def identificadores_possiveis(nota: NotaCandidata) -> tuple[str, ...]:
    """Todos os ids pelos quais essa venda pode ja estar gravada no banco.

    No Pix o identificador da venda mudou junto com o layout (nov/2026): o
    STONE ID antigo era o E2E, que agora aparece em IDENTIFICADOR DA
    TRANSACAO (e com outra caixa), enquanto o id gravado passou a ser o
    IDENTIFICADOR DA COBRANCA. Casar tambem o E2E evita tratar como nova uma
    venda que ja foi importada de uma planilha do layout antigo.
    """
    candidatos = [nota.stone_charge_id]
    if nota.stone_transacao_id:
        candidatos += [nota.stone_transacao_id, nota.stone_transacao_id.upper()]
    return tuple(dict.fromkeys(candidatos))


def _sem_acento(valor: object) -> str:
    """Dobra o acento via NFKD e descarta o que sobrar de nao-ASCII.

    A acentuacao do arquivo nao e confiavel: o layout novo vem com os acentos
    corretos ("ULTIMO STATUS" com U agudo) e o antigo vinha com eles
    corrompidos pela propria exportacao da Stone (ex.: "C?DIGO DE
    AUTORIZA??O"). Os dois caem no mesmo texto ASCII.
    """
    if valor is None:
        return ""
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(valor)) if ch.isascii())


def _normalizar_cabecalho(valor: object) -> str:
    return _sem_acento(valor).strip().upper()


def _derivar_tipo_produto(produto: str) -> str:
    produto_lower = _sem_acento(produto).lower()
    if "credito" in produto_lower:
        return "Credito"
    if "debito" in produto_lower:
        return "Debito"
    if "pix" in produto_lower:
        return "PIX"
    return produto


def _parsear_datahora(valor: str | datetime | date) -> datetime:
    if isinstance(valor, datetime):
        return valor
    if isinstance(valor, date):
        return datetime(valor.year, valor.month, valor.day)
    texto = str(valor).strip()
    for formato in FORMATOS_DATA:
        try:
            return datetime.strptime(texto, formato)
        except ValueError:
            continue
    raise ValueError(f"data invalida: {valor!r}")


def _parsear_decimal(valor: str) -> Decimal:
    # "13,990000" e, se algum dia aparecer, "1.234,56".
    texto = valor.replace(" ", "")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    return Decimal(texto)


def _linhas_xlsx(conteudo: bytes) -> Iterator[tuple]:
    try:
        planilha = openpyxl.load_workbook(io.BytesIO(conteudo), data_only=True, read_only=True)
    except Exception as exc:
        raise CabecalhoInvalidoError(f"arquivo nao e um .xlsx valido: {exc}") from exc
    yield from planilha.active.iter_rows(values_only=True)


def _linhas_csv(conteudo: bytes) -> Iterator[tuple]:
    texto = None
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            texto = conteudo.decode(codificacao)
            break
        except UnicodeDecodeError:
            continue
    if texto is None:
        texto = conteudo.decode("latin-1")

    primeira_linha = texto.split("\n", 1)[0]
    separador = max(SEPARADORES_CSV, key=primeira_linha.count)
    if primeira_linha.count(separador) == 0:
        # Nem zip (xlsx) nem texto tabular: provavelmente um PDF, uma imagem
        # ou um arquivo trocado no upload. Dizer isso e mais util que listar
        # todas as colunas que "faltam" num cabecalho de uma coluna so.
        raise CabecalhoInvalidoError(
            "arquivo nao e um .xlsx nem um .csv de relatorio de vendas da Stone"
        )
    for linha in csv.reader(io.StringIO(texto, newline=""), delimiter=separador):
        yield tuple(linha)


def parsear_relatorio_stone(conteudo: bytes) -> ResultadoParse:
    """Le o relatorio de vendas da Stone (.xlsx ou .csv, 1 linha = 1 venda).

    O formato e detectado pelo conteudo, nao pela extensao: a mesma
    exportacao esta disponivel nos dois formatos e a planilha e enviada por
    upload, onde o nome do arquivo nao e garantia de nada.

    Sem agrupamento por parcela -- diferente do relatorio de recebimentos
    (formato mais antigo), esse relatorio de vendas ja traz uma linha por
    venda inteira, sem quebrar em parcelas liquidadas separadamente. Nao
    acessa banco: nao sabe se uma nota ja foi emitida antes (isso e
    responsabilidade de quem chama). Nao levanta excecao por causa de uma
    linha invalida -- so por cabecalho incompativel ou arquivo corrompido,
    que invalidam o arquivo inteiro.
    """
    linhas = (
        _linhas_xlsx(conteudo) if conteudo.startswith(ASSINATURA_XLSX) else _linhas_csv(conteudo)
    )
    try:
        cabecalho = next(linhas)
    except StopIteration:
        raise CabecalhoInvalidoError("planilha vazia")

    posicoes = {
        _normalizar_cabecalho(valor): posicao for posicao, valor in enumerate(cabecalho)
    }

    indices: dict[str, int] = {}
    faltando: list[str] = []
    for campo, aceitos in COLUNAS_OBRIGATORIAS.items():
        posicao = next((posicoes[nome] for nome in aceitos if nome in posicoes), None)
        if posicao is None:
            faltando.append(" ou ".join(aceitos))
        else:
            indices[campo] = posicao
    if faltando:
        raise CabecalhoInvalidoError(
            f"colunas obrigatorias ausentes no cabecalho: {sorted(faltando)}"
        )

    # So existe no layout novo -- ver identificadores_possiveis().
    idx_transacao = posicoes.get("IDENTIFICADOR DA TRANSACAO")

    # Opcional, e localizada por aproximacao: o cabecalho antigo chegava com
    # a acentuacao corrompida ("C?DIGO DE AUTORIZA??O" -> "CDIGO DE
    # AUTORIZAO"), entao casar a string exata seria fragil. Precisa excluir
    # "DATA DA AUTORIZACAO", que tambem contem "AUTORIZA" no layout novo.
    idx_codigo_autorizacao = next(
        (
            posicao for nome, posicao in posicoes.items()
            if "AUTORIZA" in nome and "DATA" not in nome
        ),
        None,
    )

    def _coluna(linha: tuple, campo: str) -> str:
        posicao = indices[campo]
        if posicao >= len(linha):
            raise ValueError(f"linha sem a coluna {campo}")
        valor = linha[posicao]
        return "" if valor is None else str(valor).strip()

    def _celula(linha: tuple, posicao: int | None) -> str | None:
        if posicao is None or posicao >= len(linha) or linha[posicao] is None:
            return None
        return str(linha[posicao]).strip() or None

    resultado = ResultadoParse(notas=[])
    for linha in linhas:
        if linha is None or all(valor in (None, "") for valor in linha):
            continue
        try:
            status = _coluna(linha, "ultimo_status")
            if status != STATUS_APROVADO:
                resultado.ignoradas["status_nao_aprovado"] += 1
                continue
            data_da_venda = _parsear_datahora(linha[indices["data_da_venda"]])
            data_ultimo_status = _parsear_datahora(linha[indices["data_ultimo_status"]])
            valor = _parsear_decimal(_coluna(linha, "valor"))
            stone_id = _coluna(linha, "stone_id")
            if not stone_id:
                raise ValueError("identificador da venda vazio")
            produto = _coluna(linha, "produto")
            if not produto:
                raise ValueError("forma de pagamento vazia")
        except (IndexError, KeyError, TypeError, ValueError, InvalidOperation):
            resultado.ignoradas["linha_invalida"] += 1
            continue

        if valor <= 0:
            # Venda estornada por inteiro: continua "Aprovada" no relatorio,
            # mas nao sobrou faturamento pra emitir nota.
            resultado.ignoradas["totalmente_estornada"] += 1
            continue

        resultado.notas.append(
            NotaCandidata(
                stone_charge_id=stone_id,
                stone_transacao_id=_celula(linha, idx_transacao),
                data_da_venda=data_da_venda,
                data_vencimento=data_da_venda.date(),
                data_ultimo_status=data_ultimo_status,
                valor=valor,
                produto=produto,
                tipo_produto=_derivar_tipo_produto(produto),
                bandeira=_celula(linha, indices["bandeira"]),
                codigo_autorizacao=_celula(linha, idx_codigo_autorizacao),
            )
        )

    return resultado
