# -*- coding: utf-8 -*-
"""Play iadeleri düzenli eşitlenir; bir hata döngüyü durdurmaz."""
import asyncio

from yerimebak_ai_v5.services import google_play_service as gp


def test_yalniz_hizmet_hesabi_varken_calisir(monkeypatch):
    monkeypatch.delenv("GOOGLE_PLAY_SERVICE_ACCOUNT_JSON", raising=False)
    assert gp.configured() is False
    monkeypatch.setenv("GOOGLE_PLAY_SERVICE_ACCOUNT_JSON", "{}")
    assert gp.configured() is True


def test_hata_sonrasi_dongu_surer(monkeypatch):
    calls = []

    def sync():
        calls.append(1)
        if len(calls) == 1:
            raise gp.GooglePlayError("ağ")
        return {"voided_count": 0}

    monkeypatch.setattr(gp, "sync_voided_purchases", sync)

    async def run():
        task = asyncio.create_task(gp.voided_loop(interval_seconds=0, first_delay=0))
        while len(calls) < 3:
            await asyncio.sleep(0.01)
        task.cancel()

    asyncio.run(asyncio.wait_for(run(), 5))
    assert len(calls) >= 3
