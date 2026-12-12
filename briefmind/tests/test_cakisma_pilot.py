import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
import wave

import numpy as np

from konusmaci import _cekirdek_ortusmeleri
from tools.cakisma_pilot import dene, pilot


class Pilot(unittest.TestCase):
    def test_aralik(self):
        a = [(0, 10, 0)]
        b = [(0, 3, 0), (2, 4, 0), (5, 6, 1), (6, 6.1, 0), (7, 12, 0)]
        self.assertEqual(_cekirdek_ortusmeleri(a, b, 1, 8, .3, lambda s, *_: s),
                         [[1, 4], [7, 8]])

    def test_sessiz(self):
        self.assertEqual(dene(np.zeros(50), None)["durum"], "sessiz")

    def test_ayni(self):
        x = np.arange(100)
        self.assertEqual(dene(x, lambda v: [[v, v]])["durum"], "ayrim_zayif")

    def test_bicim(self):
        self.assertEqual(dene(np.ones(50), lambda x: x)["durum"], "model_ciktisi_gecersiz")

    def test_sonlu(self):
        self.assertEqual(dene(np.ones(50), lambda x: np.full((1, 2, 50), np.nan))["durum"],
                         "model_ciktisi_gecersiz")

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.dir = self.root / "olcum"
        (self.dir / "klipler").mkdir(parents=True)
        self.rows = self.root / "satirlar.jsonl"
        self.k = dict(no=8, klip_no=77, akis="loopback", bas=100, bit=101,
                      sesli_ofset=3200, sesli_son=19200)
        self.s = dict(klip_no=8, akis="loopback", cakisma=True, cakisma_araliklari=[[100.1, 100.6]])
        with wave.open(str(self.dir / "klipler/0008.wav"), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(np.arange(20000, dtype="<i2").tobytes())

    def calis(self, *args):
        self.rows.write_text(json.dumps(self.s), encoding="utf-8")
        (self.dir / "klipler.jsonl").write_text(json.dumps(self.k), encoding="utf-8")
        return list(pilot(self.root, self.rows, *args))

    def test_ofset(self):
        def ayir(x):
            self.assertEqual(len(x), 8000)
            self.assertEqual(x[0], 4800 / 32768)
            return [[x, np.sin(np.arange(len(x)))]]
        stt = Mock()
        stt.coz.side_effect = [[{"text": "a"}], [{"text": "b"}]]
        self.assertEqual(self.calis(ayir, stt)[0]["kanallar"], ["a", "b"])
        self.assertEqual(stt.coz.call_count, 2)

    def test_mikrofon(self):
        self.s["akis"] = "mikrofon"
        self.assertEqual(self.calis(), [])

    def test_eski(self):
        del self.k["sesli_ofset"]
        self.assertEqual(self.calis()[0]["durum"], "ofset_yok")

    def test_eksik(self):
        self.s["cakisma_araliklari"] = [[99, 101]]
        self.assertEqual(self.calis()[0]["durum"], "aralik_hatasi")

    def test_hata(self):
        self.assertEqual(self.calis(Mock(side_effect=TimeoutError))[0]["durum"], "servis_hatasi")

    def test_saat(self):
        self.k["bit"] += .2
        self.assertEqual(self.calis()[0]["durum"], "saat_kaymasi")

    def test_model_yok(self):
        self.assertEqual(self.calis()[0]["ornek"], 8000)
