# Kitap Tarama

Kitap ve belge tarama sistemi: telefonla çekilen sayfalar sunucuda düzeltilir, Türkçe metni
okunur, arşivlenir ve aranabilir PDF, Word veya metin olarak indirilir. Ekip içi kullanım için
tasarlandı ve tamamen kendi sunucunuzda çalışır.

## Neler yapar

- **Tarama:** Belge kenarını otomatik bulur, perspektifi düzeltir (eğik çekimde de gerçek sayfa
  oranı), gölgeyi temizler. Filtreler: renkli belge, gri, siyah-beyaz, orijinal.
- **Kitap modu:** Açık kitabın tek fotoğrafından sol ve sağ sayfayı ayırır, sayfa kıvrımını düzeltir.
- **Türkçe OCR:** Her sayfanın metni otomatik okunur (Tesseract). Başka diller de seçilebilir.
- **Dışa aktarma:** Aranabilir PDF (metin seçilebilir), Word (DOCX), düz metin (TXT).
- **Arşiv:** İç içe klasörler, renkli etiketler, Türkçe tam metin arama (kök bulma,
  Türkçe karaktersiz yazım, ses düşmesi: "şehir" araması "şehri"ni bulur).
- **Ekip:** Yönetici ve üye rolleri, kullanıcı yönetimi.
- **Mobil:** Android uygulaması (APK). İnternet yokken çekilen fotoğraflar telefonda bekler,
  bağlantı gelince gönderilir. Web paneli telefonda da çalışır.
- **Bakım:** Otomatik günlük yedek, panelden yedek indirme ve geri yükleme.

## Bölümler

| Klasör | İçerik |
|---|---|
| `backend/` | Python API (FastAPI) ve işleme worker'ı: görüntü işleme, OCR, dışa aktarma, yedekleme |
| `web/` | Web paneli (React). Android uygulaması da bu kodu kullanır |
| `mobile/android/` | Android uygulama projesi (Capacitor) |
| `docs/` | Kurulum, kullanım kılavuzu, mimari ve API belgeleri |
| `Dockerfile`, `docker-compose.yml` | Tek imaj: panel + API + worker |
| `.github/workflows/` | Otomatik testler ve APK derlemesi |

## Hızlı başlangıç

**Coolify:** Depoyu Docker Compose olarak ekle → Deploy → açılan adreste yönetici hesabını oluştur.
Ortam değişkeni girmen gerekmez (ayrıntılar: [docs/kurulum.md](docs/kurulum.md)).

**Yerelde:**

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build
```

`http://localhost:8000` adresini açıp yönetici hesabını oluştur.

## Belgeler

- [Kurulum](docs/kurulum.md) — sunucu (Coolify), Android uygulaması, güncelleme, yedekten dönüş
- [Kullanım kılavuzu](docs/kullanim-kilavuzu.md) — ekip üyeleri için
- [Android uygulaması](mobile/README.md) — APK derleme ve imzalama
- [Mimari](docs/mimari.md) — bileşenler, işleme hattı, güvenlik kararları
- [API](docs/api.md) — uç noktalar
- [Sürüm notları](docs/surum-notlari.md)
