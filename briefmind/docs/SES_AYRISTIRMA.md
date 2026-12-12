# Teams’te aynı anda konuşan iki kişiyi ayırma

Bu dalın tabanı `briefmind-asama2` (5c3b294). Mevcut Whisper STT ve Qwen API ayarları korunur. Yeni servis yalnız uzak katılımcıların çakışan konuşmaları için kullanılır. İstemciye PyTorch kurulmaz. Bu dal kaynak kod içerir. Depoda önceden bulunan EXE bu özelliği içermez.

## 1. Mevcut kuruluma dokunmadan deneme

Repo kökünden ayrı bir çalışma dizini oluşturun.

```powershell
git fetch origin briefmind-asama3-ses-ayristirma
git worktree add --detach ../briefmind-deneme origin/briefmind-asama3-ses-ayristirma
Set-Location ../briefmind-deneme/briefmind
```

Kurum içi API adreslerini taşıyan yerel config.json dosyanızın bir kopyasını bu deneme dizininde kullanın. Anahtarları veya gerçek toplantı verisini Git'e eklemeyin. Windows'ta mevcut BriefMind Python ortamıyla `python app.py` çalıştırın. Özellik kapalıyken yeni servis gerekmez. PyInstaller gerekiyorsa yalnız bu ayrı kopyada `derle.bat` çalıştırın. Mevcut derleme betiği config.json dosyasını da dist altına kopyalar. Bu dosyayı dağıtım paketine koymayın.

Kurum servisi olmadan sentetik testi çalıştırmak için proje bağımlılıklarına ek olarak pytest, FastAPI ve httpx kurulu olmalı. Testlerde geçici sunucu sadece 127.0.0.1 üzerinde dinler. Üretim uç noktalarına gitmez.

```powershell
python -m pytest -q tests/test_ayristirma.py tests/test_cakisma_pilot.py
```

## 2. Ayrıştırma servisini bir kez kurma

Kurum içinde yeni bir API gereklidir. Whisper veya Qwen adresi bu alana yazılmaz. Ağ erişimi olan onaylı model hazırlama ortamında [Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) erişim koşullarını kabul edin. [SepFormer WHAMR 16 kHz](https://huggingface.co/speechbrain/sepformer-whamr16k) sürümünü kullanın. 8 kHz modellere ait dosyalar uymaz. Model kaynaklarını, lisanslarını ve dosya bütünlüğünü kurum sürecine göre kontrol edin. SpeechBrain model tanımları çalıştırılabilir bileşenler içerebilir.

```bash
cd deploy/ayristirma
python -m pip install huggingface-hub==0.36.2
hf auth login
python modeller.py /tmp/briefmind-modeller
python modeller.py /tmp/briefmind-modeller --dogrula
```

İndirme betiği model revizyonlarını ve dosya SHA-256 değerlerini modeller.json içine yazar. Aktarımdan sonra güvenilir manifestle karşılaştırın. Model dizinini Docker derleme bağlamının dışında tutun. Model erişim anahtarını çalışma ortamına taşımayın.

### Linux üzerinde servis testi

Python 3.12, FFmpeg ve libsndfile olan bir ortamda sunucu bağımlılıklarını ayrı sanal ortama kurun. Kurumun CPU veya GPU paket deposunu kullanın. Varsayılan ayar CPU. `BRIEFMIND_SEP_TOKEN` her iki uçta aynı, yalnız bu hizmete özel bir ASCII erişim anahtarıdır. Anahtarı kurumun gizli bilgi yöneticisinden süreç ortamına aktarın.

```bash
python -m pip install -r requirements.txt
export MODEL_DIR=/tmp/briefmind-modeller
python -m uvicorn servis:app --host 127.0.0.1 --port 8080 --workers 1 --no-access-log
```

Sunucu başlangıçta iki modeli yükler. İstek sırasında model indirmez. `GET /health` hazır olduğunda 16 kHz ve 2 kanal döner. Gerçek süreyi donanımınızda ölçün. Servis tek eşzamanlı istek alır, meşgulse 429 döner. Birden çok kullanıcı için ölçümden sonra replika sayısını artırın.

### OpenShift

[Dockerfile](../deploy/ayristirma/Dockerfile) ve [openshift.yaml](../deploy/ayristirma/openshift.yaml) servis dizininde. Örnek kaynak limitleri kapasite garantisi vermez. Kurumun imaj ve paket aynalarını kullanın.

1. Model dizininin içeriğini `briefmind-modeller` PVC köküne yerleştirin. Konteynerde /models/sepformer-whamr16k ve /models/speaker-diarization-community-1 bulunmalı. Pod kullanıcısına okuma izni verin.
2. `briefmind-ayristirma` Secret içinde `token` anahtarını tanımlayın. Sunucu açıkken anahtar değişirse podu yenileyin.
3. Servis dizininden imajı oluşturun. Aşağıdaki IMAGE değişkenine kurum kayıt deposundaki tam imaj adını ve sürümünü verin. Önce namespace ve cluster bağlamını doğrulayın.

```bash
docker build -t "$IMAGE" .
docker push "$IMAGE"
sed "s@image: briefmind-ayristirma:1@image: ${IMAGE:?}@g" openshift.yaml | oc apply -f -
oc rollout status deployment/briefmind-ayristirma
```

Manifest bir iç Service ve dışa giden trafiği kısıtlayan politika oluşturur. Genel erişime açık Route oluşturmaz. Kurum içi TLS ağ geçidini ve erişim politikasını kullanın. İlk denemede yetkili test bilgisayarından `oc port-forward service/briefmind-ayristirma 8080:8080` kullanılabilir. Bu durumda aşağıdaki localhost örneği geçerlidir. Uzak sunucular için HTTPS ve güvenilir sertifika gerekir.

## 3. Deneme istemcisini açma

Aşağıdaki alanları **mevcut** config.json içine ekleyin. Dosyanın tamamını değiştirmeyin. Uygulamayı yeniden başlatın. Yeni API için sistem sertifika deposuna uygun bir CA paketi veya mevcut ca_bundle yolu kullanılır. Yeni API'de TLS doğrulaması açıktır, yönlendirmeler izlenmez. Whisper ve Qwen kendi bağlantı ayarlarını kullanır.

```json
{
  "ayristirma": true,
  "ayristirma_url": "http://127.0.0.1:8080",
  "ayristirma_kelime_zamani": false,
  "ayristirma_nota_ekle": false
}
```

İstemci sürecine de BRIEFMIND_SEP_TOKEN verin. İlk komut yalnız sağlık kontrolü yapar. İkinci komut seçtiğiniz ses dosyasını yeni servise, başarılı olursa iki kanalı mevcut Whisper sunucusuna gönderir. Yalnızca bu amaçla hazırlanmış izinli örnek kullanın.

```powershell
python tools/ayristirma_dene.py
python tools/ayristirma_dene.py --wav deneme.wav --stt --metin
python app.py
```

Örnek WAV mono, 16 kHz, 16 bit PCM ve 1–12 saniye olmalı. İki kişi farklı cümleleri en az iki saniye üst üste söylesin. Örneğin biri “Raporu yarın sabah göndereceğim”, diğeri “Test tablosunu bu akşam kontrol ederim” desin. `--metin` olmadan içerik terminale yazılmaz.

## 4. Canlı akış ve kabul kontrolü

Teams canlı altyazısını açın. Sizin mikrofonunuz ve uzak katılımcılar zaten ayrı kaydedilir. Deneme için siz dinlerken **iki uzak katılımcı** önce sırayla, sonra aynı anda konuşmalı.

- Teams altyazı zamanlarının kesiştiği, 1–12 saniyelik uygun loopback klibinin **tamamı** bellekten alınır. En uzun kesişim kontrol penceresidir. Eksik ses ve saat sıçraması atlanır. Sadece mikrofona gelen ses yeni API'ye gönderilmez. Windows loopback başka uygulamalardan gelen sesleri de içerebilir.
- Pyannote klipte iki kişi ve aday pencerede en az 200 ms ortak konuşma bulursa SepFormer klibi iki kanala ayırır. Üç veya daha fazla konuşmacı algılanırsa işlem atlanır. 204 yanıtı doğrulanamayan çakışmadır. Tek bir başarısızlık ana kaydı durdurmaz.
- Her kanal ayrı Whisper isteğidir. Kalite kontrolleri zayıf, fazla benzer veya şüpheli sonuçları eler. Bunlar doğruluk garantisi vermez. Canlı sekmesinde özgün satırın altında Ses 1 ve Ses 2 görünür. Geçmişte zaman bağlantısından da görülebilir. Kanal numarası yalnız o klip için geçerlidir.
- İsteğe bağlı `ses_izi: true` için istemcide sherpa-onnx ve `ses_izi_model` yolunda uyumlu bir konuşmacı gömme modeli gerekir. İki ad için de en az beş güvenilir örnek ve birbirinden farklı güçlü eşleşmeler varsa adlar soru işaretiyle gösterilir. Önceki toplantılardan ses profili alınmaz.
- `ayristirma_kelime_zamani` açıkken ek Whisper istemcisi kelime zamanı ister. Servis 400/422 dönerse normal isteğe döner. Gelen ilk ve son kelime zamanları kanal verisinde klibe göre saniye olarak saklanır.
- `ayristirma_nota_ekle` kapalıyken Qwen'in girdisi aynıdır. Açıldığında başarılı kanal metinleri özette özgün karışık cümlenin yerini alır. Belirsizlik işaretleri korunur. Bu konuşmalardan kesin görev sahibi üretilmez. Kapanan bir parça güncellenirse özet yenilenir. Ham metin korunur.
- Kuyrukta en fazla dört bekleyen iş bulunur. 30 saniyeyi geçen işler atlanır. Kapanışta en fazla yaklaşık dört saniye beklenir. Geç gelen sonuçlar yazılmaz. Sunucu kesilirse veya ad kararı değişirse özgün metin kullanılmaya devam eder.
- İkinci denemede servisi durdurun. Ana transkriptin kesilmediğini, Olaylar sekmesinin hatayı bildirdiğini kontrol edin. Geri dönüş için `ayristirma` değerini false yapıp yeniden başlatın. Eski toplantıların diske yazılmış metinleri bu ayarla silinmez.

## 5. Ölçüm seçeneği

Normal kullanımda ölçüm kaydı gerekmez. İzinli testte `olcum_kaydi` açıkken WAV ve altyazı verileri diske yazılır. `python tools/replay.py toplantilar/TEST --cikti tekrar` ardından `python tools/cakisma_pilot.py toplantilar/TEST tekrar/satirlar.jsonl adaylar.jsonl` komutlarıyla aday aralıkları inceleyin. Eski kayıtta örnek ofseti bilinmiyorsa araç kesim yapmaz. Bu yardımcı aracın isteğe bağlı ONNX yolu ayrı bir deneydir. Canlı servis SpeechBrain kullanır. İki kanalı referans cümlelerle her iki sırada karşılaştırıp sözcük kaybını, tekrarı, yanlış isim sayısını ve gecikmeyi ölçün.
