"""Yalnız model hazırlama makinesinde çalıştırılır. Toplantı verisi kullanmaz."""
import argparse
import hashlib
import json
from pathlib import Path


def manifest(kok):
    sonuc = {}
    for d in ("sepformer-whamr16k", "speaker-diarization-community-1"):
        for p in sorted((kok / d).rglob("*")):
            if p.is_file() and ".cache" not in p.parts:
                h = hashlib.sha256()
                with p.open("rb") as f:
                    for parca in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(parca)
                sonuc[p.relative_to(kok).as_posix()] = h.hexdigest()
    return sonuc


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("klasor", type=Path)
    ap.add_argument("--dogrula", action="store_true")
    args = ap.parse_args()
    hedef = args.klasor
    dosya = hedef / "modeller.json"
    if args.dogrula:
        kayit = json.loads(dosya.read_text(encoding="utf8"))
        if not kayit["sha256"] or kayit["sha256"] != manifest(hedef):
            raise SystemExit("Dosyalar manifestle eşleşmiyor")
        print("Model dosyaları doğrulandı.")
    else:
        from huggingface_hub import HfApi, snapshot_download
        if hedef.exists() and any(hedef.iterdir()):
            raise SystemExit("Boş bir hedef dizin kullanın")
        surum = {}
        for repo in ("pyannote/speaker-diarization-community-1", "speechbrain/sepformer-whamr16k"):
            surum[repo] = HfApi().model_info(repo).sha
            snapshot_download(repo, revision=surum[repo], local_dir=hedef / repo.split("/")[1],
                              ignore_patterns=["*.wav", "*.mp3", "*.md", "*.png", "*.jpg"])
        dosya.write_text(json.dumps(dict(revisions=surum, sha256=manifest(hedef)), indent=2), encoding="utf8")
