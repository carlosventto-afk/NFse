"""Ligacao das filas de documentos de entrada ao worker."""
import asyncio

import pytest

import app.worker as worker


async def test_loop_entrada_chama_as_quatro_filas_de_entrada(monkeypatch):
    chamadas = []
    voltas = 0

    async def passo(_fabrica, nome, funcao):
        nonlocal voltas
        chamadas.append((nome, funcao))
        if len(chamadas) == 8:  # duas voltas completas
            raise asyncio.CancelledError
        return False

    monkeypatch.setattr(worker, "_passo", passo)
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(worker._loop_entrada(None, intervalo_segundos=0), timeout=5)
    assert [n for n, _ in chamadas[:4]] == [
        "coleta de entrada", "ciencia da operacao", "envio de entrada", "exclusao de entrada"]
    assert [f for _, f in chamadas[:4]] == [
        worker.consultar_um_cursor, worker.registrar_ciencias_pendentes,
        worker.processar_envio_entrada, worker.excluir_vencidos]


async def test_worker_inicia_a_fila_de_entrada_em_paralelo_e_a_encerra(monkeypatch):
    iniciou, cancelou = asyncio.Event(), []

    async def entrada_travada(_fabrica, *a, **k):
        iniciou.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            cancelou.append(True)
            raise

    async def monitor(_fabrica):
        await asyncio.sleep(3600)

    async def filas(_fabrica, _i):
        await iniciou.wait()
        raise asyncio.CancelledError

    monkeypatch.setattr(worker, "_loop_entrada", entrada_travada)
    monkeypatch.setattr(worker, "loop_monitor", monitor)
    monkeypatch.setattr(worker, "_loop_filas", filas)
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(worker.loop_worker(None), timeout=5)
    await asyncio.sleep(0)
    assert cancelou == [True]
