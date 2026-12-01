"""Informatica whitelist kontrol API'si.

GET /api/v1/infa-whitelist/check?folder=<FOLDER>&workflow=<WF>     başlık: X-API-Key
  200 {"folder": ..., "workflow": ..., "is_unauthorized": 0 | 1}    1 = uyarı, 0 = devam
  400 parametre eksik    401 anahtar yok/yanlış
  502 fonksiyon 0/1 dışında değer döndürdü    503 veritabanına ulaşılamadı
Hata hiçbir zaman 0 olarak dönmez: çağıran 200 dışındaki her yanıtı "kontrol yapılamadı" saymalıdır.
Ayarlar ortam değişkenlerinden ya da çalışma dizinindeki .env dosyasından okunur (.env.example).
"""

import hmac
import logging
from typing import Optional  # iş bilgisayarı Python 3.9: "X | None" çalışmaz

import oracledb
from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("iwc")
# İstekten gelen değerler yalnız bind olarak gider, SQL metnine girmez.
CHECK_SQL = "SELECT EDWPARAM.FN_CHECK_INFA_WHITELIST(:p_folder, :p_workflow) FROM DUAL"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", env_prefix="IWC_",
                                      extra="ignore", hide_input_in_errors=True)
    db_user: str = Field(min_length=1)
    db_password: str = Field(min_length=1)
    db_dsn: str = Field(min_length=1)  # host:port/servis_adı ya da tam TNS tanımı
    api_keys: str  # virgülle birden çok anahtar: yenilemede eski ve yeni birlikte geçerli olur


def create_app(settings: Optional[Settings] = None, pool=None) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = settings or Settings()
    keys = [k.strip().encode() for k in s.api_keys.split(",") if k.strip()]
    if not keys or min(map(len, keys)) < 32:
        raise ValueError("IWC_API_KEYS: en az bir anahtar gerekli, her biri en az 32 karakter")
    # Havuz açılırken veritabanı beklenmez; veritabanı kapalıyken de uygulama ayağa kalkar.
    pool = pool or oracledb.create_pool(
        user=s.db_user, password=s.db_password, dsn=s.db_dsn, min=1, max=4,
        getmode=oracledb.POOL_GETMODE_TIMEDWAIT, wait_timeout=5000, tcp_connect_timeout=5)
    # Belge uçları kapalı: anahtarsız yüzey yalnız /api/health.
    app = FastAPI(title="Infa Whitelist API", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/api/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/v1/infa-whitelist/check")
    def check(response: Response, folder: str = "", workflow: str = "", x_api_key: str = Header("")) -> dict:
        given = x_api_key.encode()
        if not any([hmac.compare_digest(given, k) for k in keys]):
            raise HTTPException(401, "API anahtarı eksik ya da geçersiz.")
        folder, workflow = folder.strip(), workflow.strip()
        # Boş değer fonksiyona gitmez: fonksiyon boşa 0 döner, bu "devam" demektir.
        if not folder or not workflow or max(len(folder), len(workflow)) > 255:
            raise HTTPException(400, "folder ve workflow zorunlu (en çok 255 karakter).")
        try:
            with pool.acquire() as conn:
                conn.call_timeout = 5000  # ms
                with conn.cursor() as cur:
                    cur.execute(CHECK_SQL, {"p_folder": folder, "p_workflow": workflow})
                    value = cur.fetchone()[0]
        except oracledb.Error as exc:
            log.error("veritabanı hatası folder=%r workflow=%r: %s", folder, workflow, exc)
            raise HTTPException(503, "Kontrol yapılamadı: veritabanına ulaşılamadı.") from None
        if value not in (0, 1, "0", "1"):  # NULL ve başka her değer hatadır; sessizce 0 sayılmaz
            log.error("beklenmeyen değer folder=%r workflow=%r: %r", folder, workflow, value)
            raise HTTPException(502, "Kontrol yapılamadı: fonksiyon beklenmeyen değer döndürdü.")
        log.info("kontrol folder=%r workflow=%r sonuc=%s", folder, workflow, value)
        response.headers["Cache-Control"] = "no-store"  # ara katman eski bir 0'ı önbellekten vermesin
        return {"folder": folder, "workflow": workflow, "is_unauthorized": int(value)}

    return app
