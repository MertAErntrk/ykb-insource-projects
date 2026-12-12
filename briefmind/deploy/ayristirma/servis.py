"""Tek işçili, dosya yazmayan 16 kHz PCM ayrıştırma servisi."""
import hmac
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

HZ = 16000


def dogrula(araliklar, bas, bit):
    """İki farklı konuşmacının aday pencerede en az 200 ms ortak konuşması."""
    if len({k for _, _, k in araliklar}) != 2:
        return False
    return any(k != l and min(b, d, bit) - max(a, c, bas) >= .2
               for a, b, k in araliklar for c, d, l in araliklar)


class Modeller:
    def __init__(self):
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        import torch
        from pyannote.audio import Pipeline
        from speechbrain.inference.separation import SepformerSeparation

        self.torch = torch
        cihaz = os.getenv("DEVICE", "cpu")
        kok = Path(os.getenv("MODEL_DIR", "/models")).resolve(strict=True)
        ayir = (kok / "sepformer-whamr16k").resolve(strict=True)
        kontrol = (kok / "speaker-diarization-community-1").resolve(strict=True)
        self.kontrol = Pipeline.from_pretrained(str(kontrol))
        self.kontrol.to(torch.device(cihaz))
        self.ayir = SepformerSeparation.from_hparams(
            source=str(ayir), savedir="/tmp/briefmind-sep", run_opts={"device": cihaz})
        if self.ayir.hparams.sample_rate != HZ or self.ayir.hparams.num_spks != 2:
            raise ValueError("16 kHz, iki kanallı SepFormer gerekli")

    def __call__(self, ses, bas, bit):
        with self.torch.inference_mode():
            x = self.torch.from_numpy(ses).unsqueeze(0)
            sonuc = self.kontrol({"waveform": x, "sample_rate": HZ})
            bantlar = [(t.start, t.end, k) for t, k in sonuc.speaker_diarization]
            if not dogrula(bantlar, bas, bit):
                return None
            return self.ayir.separate_batch(x)[0].detach().cpu().numpy()


def uygulama(yukle=Modeller):
    @asynccontextmanager
    async def omur(app):
        key = os.environ.get("BRIEFMIND_SEP_TOKEN", "").strip()
        if not key or not key.isascii():
            raise RuntimeError("BRIEFMIND_SEP_TOKEN gerekli")
        app.state.auth = "Bearer " + key
        app.state.model = yukle()
        yield

    api = FastAPI(lifespan=omur, docs_url=None, redoc_url=None, openapi_url=None)
    kilit = threading.Lock()

    @api.get("/health")
    def saglik():
        return {"hz": HZ, "channels": 2}

    @api.post("/v1/separate")
    async def istek(request: Request):
        h = request.headers
        if not hmac.compare_digest(h.get("authorization", "").encode(), api.state.auth.encode()):
            raise HTTPException(401)
        if h.get("content-type") != "application/octet-stream":
            raise HTTPException(415)
        try:
            n = int(h.get("content-length", "-1"))
            a, b = float(h["x-start"]), float(h["x-end"])
        except (KeyError, ValueError):
            raise HTTPException(400)
        if not (2 * HZ <= n <= 24 * HZ and n % 2 == 0):
            raise HTTPException(413)
        if not 0 <= a < b <= n / (2 * HZ) + .001:
            raise HTTPException(422)
        if not kilit.acquire(blocking=False):
            raise HTTPException(429)
        try:
            data = bytearray()
            async for blok in request.stream():
                if len(data) + len(blok) > n:
                    raise HTTPException(413)
                data.extend(blok)
            if len(data) != n:
                raise HTTPException(400)
            x = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
            y = await run_in_threadpool(api.state.model, x, a, b)
            if y is None:
                return Response(status_code=204)
            if y.shape != (len(x), 2) or not np.isfinite(y).all():
                raise HTTPException(502)
            y = y / max(1., float(np.max(np.abs(y))))
            return Response((y * 32767).astype("<i2").tobytes(), media_type="application/octet-stream",
                            headers={"Cache-Control": "no-store"})
        finally:
            kilit.release()
    return api


app = uygulama()
