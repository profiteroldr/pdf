# Kurulum

## Gereksinimler

- Docker ve Docker Compose (Coolify sunucusunda zaten var)
- Önerilen sunucu: **2 çekirdek, 4 GB RAM**. Her ek OCR worker'ı yaklaşık 1 çekirdek ve 0,5–1 GB RAM ister.
- Bir alan adı veya alt alan adı (ör. `tarama.alanadiniz.com`). Android uygulaması **HTTPS** gerektirir.

Disk ihtiyacı kabaca: sayfa başına 1,5–3 MB (orijinal fotoğraf + işlenmiş görsel + OCR PDF'i).
10.000 sayfa için yaklaşık 20–30 GB ve aynı büyüklükte yedek alanı planlayın.

## 1. Ortam değişkenleri

```bash
cp .env.example .env
```

| Değişken | Zorunlu | Açıklama |
|---|---|---|
| `POSTGRES_PASSWORD` | ✔ | Veritabanı şifresi. Uzun ve rastgele olsun. |
| `SECRET_KEY` | ✔ | Oturum anahtarı. Üretmek için: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD` | İlk kurulumda | İlk yönetici. Şifre en az 10 karakter. |
| `BACKUP_INTERVAL_HOURS`, `BACKUP_KEEP` | | Otomatik yedek sıklığı (varsayılan 24 saat) ve tutulacak sayısı (7). |
| `WORKER_REPLICAS` | | Aynı anda kaç sayfa işlenecek / OCR yapılacak (varsayılan 1). |
| `MAX_UPLOAD_MB` | | Tek fotoğrafın en büyük boyutu (varsayılan 25). |

> `SECRET_KEY` değiştirilirse herkesin oturumu kapanır. `POSTGRES_PASSWORD` ilk kurulumdan sonra
> değiştirilecekse veritabanının içinde de değiştirilmelidir.

## 2. Yerelde çalıştırma

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build
docker compose ps        # tüm servisler "healthy" olmalı
```

Panel: `http://localhost:8000` · Sağlık kontrolü: `http://localhost:8000/api/v1/health`

İlk derleme birkaç dakika sürer (web paneli derlenir, Tesseract kurulur).

## 3. Coolify'a kurulum

1. Projeyi GitHub'a yükleyin (`.env` dosyası `.gitignore` sayesinde yüklenmez).
2. Coolify → **New Resource → Docker Compose** → GitHub deposunu seçin. Compose dosyası: `docker-compose.yml`.
3. **Environment Variables** bölümüne `.env.example` içindeki değişkenleri girin.
4. Yalnızca **`api`** servisine alan adı atayın (ör. `https://tarama.alanadiniz.com`), port **8000**.
   Web paneli ve API bu tek adresten çalışır. Veritabanına, Redis'e ve worker'a alan adı vermeyin.
5. **Deploy**. İlk açılışta veritabanı tabloları otomatik oluşur ve ilk yönetici hesabı açılır.
6. Kontrol: `https://tarama.alanadiniz.com/api/v1/health` → `"status":"ok"`.
7. Panelde giriş yapın, **Hesap → Şifre değiştir** ile şifrenizi değiştirin. `INITIAL_ADMIN_*`
   değişkenlerini silebilirsiniz.

Cloudflare kullanılıyorsa SSL modunu **Full (strict)** yapın. Büyük fotoğraf yüklemeleri için
Cloudflare'in 100 MB sınırı yeterlidir.

### Kalıcı veriler

| Docker volume | İçerik |
|---|---|
| `pg_data` | Veritabanı (kullanıcılar, belgeler, OCR metinleri) |
| `storage` | Fotoğraflar, işlenmiş sayfalar, OCR PDF'leri, **yedekler** (`backups/`) |
| `redis_data` | İş kuyruğu |

## 4. Android uygulaması

APK GitHub Actions ile otomatik derlenir; ayrıntılar [mobile/README.md](../mobile/README.md).

1. Depo GitHub'a gönderildiğinde **Actions → Android APK** çalışır. Bitince sayfanın altındaki
   **kitap-tarama-apk** dosyasını indirin (ZIP içinde APK).
2. APK'yı telefona aktarıp açın. "Bilinmeyen kaynaklardan yükleme" izni istenirse verin.
3. Uygulama ilk açılışta **sunucu adresini** sorar: `https://tarama.alanadiniz.com`.

APK beklemeden, Android'de Chrome ile paneli açıp menüden **Ana ekrana ekle** de diyebilirsiniz.
Bu durumda da kamera, çevrim dışı kuyruk ve tüm özellikler çalışır.

## 5. Ekip üyeleri

Panel → **Yönetim → Kullanıcılar → Kullanıcı ekle**. Komut satırından yönetici eklemek için
(ör. şifre unutulduysa):

```bash
docker compose exec api python -m app.cli create-admin --email ad@alanadi.com --name "Ad Soyad"
```

## 6. Yedekleme ve geri yükleme

- Otomatik yedek her 24 saatte bir alınır, son 7 tanesi tutulur (`BACKUP_*` ile değiştirilebilir).
- **Yönetim → Yedekler**: elle yedek alma, indirme, başka sunucudan gelen yedeği yükleme, geri yükleme.
- Yedekler aynı sunucuda durur. **Sunucu arızasına karşı düzenli olarak indirip başka bir yerde saklayın.**
- Yedek tek bir ZIP dosyasıdır: veritabanı kayıtları (`data/*.jsonl`) ve tüm sayfa dosyaları (`files/`).

**Başka sunucuya taşıma:** Yeni sunucuya kurun → ilk yöneticiyle giriş yapın → Yedekler →
"Yedek dosyası yükle" → "Geri yükle". Geri yükleme sonrası eski sunucudaki kullanıcılarla giriş yapılır.

> Geri yükleme yalnızca aynı sürümün yedeğiyle yapılabilir (veritabanı şema sürümü kontrol edilir).
> Güncelleme yaptıysanız önce yeni sürümde yeni bir yedek alın.

## 7. Güncelleme

Coolify'da yeni sürümü **Redeploy** etmeniz yeterlidir; veritabanı değişiklikleri açılışta otomatik
uygulanır. Güncellemeden önce **Yönetim → Yedekler → Şimdi yedekle** önerilir.

## 8. OCR dilleri

İmajda Türkçe ve İngilizce bulunur. Başka dil (ör. Almanca, Arapça, Osmanlıca) için Coolify'da
build argümanı ekleyin: `OCR_LANGS="tur eng deu ara ota"`. Eklenen diller belgenin
"Metin dili" listesinde görünür.

## 9. Testler (geliştirici)

```bash
# Sunucu testleri (izole veritabanıyla)
docker compose -f docker-compose.test.yml run --rm tests
docker compose -f docker-compose.test.yml down -v

# Web paneli derleme kontrolü
cd web && npm ci && npm run build

# Tarayıcıda uçtan uca test (çalışan bir sunucuya karşı)
cd web && BASE_URL=http://localhost:8000 E2E_EMAIL=... E2E_PASSWORD=... \
  E2E_IMAGES=/fotograf/klasoru CHROME=/usr/bin/google-chrome npm run e2e
```

> Sunucu testleri verilen test veritabanını her çalıştırmada **sıfırlar**. Canlı veritabanını asla
> `TEST_DATABASE_URL` olarak vermeyin.

Veritabanı modelinde değişiklik yapıldığında:

```bash
cd backend
alembic revision --autogenerate -m "degisiklik aciklamasi"   # üretilen dosyayı gözden geçirin
alembic upgrade head
```
