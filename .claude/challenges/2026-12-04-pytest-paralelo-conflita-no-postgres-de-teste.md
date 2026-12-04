# Dois pytest em paralelo quebram no Postgres de teste

**Data:** 2026-12-04
**Contexto:** adaptacao do parser ao novo layout do relatorio de vendas da Stone.

## O que aconteceu

Deixei a suite completa rodando em background e, enquanto ela rodava,
rodei um arquivo de teste em primeiro plano. O teste em primeiro plano
falhou com

```
UniqueViolationError: duplicate key value violates unique constraint
"usuarios_email_key"  DETAIL: Key (email)=(op@teste.com) already exists.
```

Nao era bug do teste: a fixture `db_session` (tests/conftest.py) faz
`drop_all`/`create_all` no **mesmo** banco (`DATABASE_URL_TEST`) a cada
teste. Duas execucoes concorrentes derrubam e recriam as tabelas uma
debaixo da outra, e o que sobra e um erro de integridade sem relacao com
o que se esta testando. Perdi duas rodadas (~20 min) investigando isso.

## Regra pratica

- **Nunca** rodar dois `pytest` ao mesmo tempo neste repo (nem
  "so um arquivinho" em paralelo com a suite). Parar o que esta em
  background (`TaskStop`) antes de rodar outro.
- A suite completa leva **~11 min** (567 testes) por causa do
  drop/create por teste. Durante o desenvolvimento, rodar so os arquivos
  afetados (segundos) e deixar a suite completa pro final, uma vez.
- `pytest -q` atras de um pipe (`| tail`) nao mostra nada ate terminar:
  o arquivo de saida fica vazio e parece travado. Usar `python -u -m
  pytest` se precisar acompanhar o progresso.
