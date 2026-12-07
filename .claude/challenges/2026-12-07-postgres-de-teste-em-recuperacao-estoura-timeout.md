# Postgres embarcado de teste estoura o timeout ao subir após desligamento sujo

**Sintoma:** a primeira rodada de pytest falha antes de qualquer teste com
`subprocess.TimeoutExpired: ... pg_ctl ... start timed out after 10.0 seconds`
ou `AssertionError` em `pgserver/postgres_server.py` (`status == 'ready'`).

**Causa:** o servidor de `tests/.pgserver-data` ficou de pé desde uma sessão
anterior e foi derrubado sem desligamento limpo. Ao subir de novo ele faz
recuperação de crash, e no Windows o fsync de recuperação tenta abrir o
próprio arquivo de log (`./log`), que está aberto pelo postmaster: "sharing
violation", com 30 s de novas tentativas. O pgserver só espera 10 s.

**Paliativo:** esperar ~40 s (o log termina com "database system is ready to
accept connections") e rodar de novo; o servidor já está no ar e o pytest
passa a reaproveitá-lo.

**Fix permanente (não aplicado):** no conftest, antes de `get_server`, rodar
`pg_ctl -D tests/.pgserver-data status` e, se houver `postmaster.pid` órfão,
`pg_ctl stop -m fast`; ou subir o timeout do pgserver.
