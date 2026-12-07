"""Municípios do IBGE (código de 7 dígitos -> nome e UF).

Tabela em `app/data/municipios_ibge.json`, gerada a partir de
https://servicodados.ibge.gov.br/api/v1/localidades/municipios em 2026-12-07.
A NF-e exige o nome do município (xMun) junto do código (cMun); daqui sai o
nome, e a busca alimenta o campo de município das telas.
"""
from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path

_ARQUIVO = Path(__file__).parent / "data" / "municipios_ibge.json"


@lru_cache(maxsize=1)
def _tabela() -> dict[str, tuple[str, str]]:
    dados = json.loads(_ARQUIVO.read_text(encoding="utf-8"))
    return {codigo: (nome, uf) for codigo, (nome, uf) in dados.items()}


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return sem_acento.lower().strip()


def municipio(codigo: str | None) -> tuple[str, str] | None:
    """(nome, UF) do município, ou None se o código não existir."""
    return _tabela().get((codigo or "").strip())


def buscar(texto: str, uf: str | None = None, limite: int = 20) -> list[dict]:
    """Municípios cujo nome contém `texto` (sem acento/maiúscula), os que
    começam com ele primeiro. Aceita também o código IBGE."""
    termo = _normalizar(texto)
    uf = (uf or "").strip().upper() or None
    if not termo:
        return []
    inicio, meio = [], []
    for codigo, (nome, sigla) in _tabela().items():
        if uf and sigla != uf:
            continue
        nome_norm = _normalizar(nome)
        if codigo.startswith(termo) or nome_norm.startswith(termo):
            inicio.append((nome_norm, codigo, nome, sigla))
        elif termo in nome_norm:
            meio.append((nome_norm, codigo, nome, sigla))
    resultado = sorted(inicio) + sorted(meio)
    return [{"codigo": c, "nome": n, "uf": s} for _, c, n, s in resultado[:limite]]
