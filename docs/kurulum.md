# Kurulum

## Gereksinimler

- Docker ve Docker Compose (Coolify sunucusunda zaten var)
- Önerilen sunucu: **2 çekirdek, 4 GB RAM**. Her ek OCR worker'ı yaklaşık 1 çekirdek ve 0,5–1 GB RAM ister.
- Bir alan adı veya alt alan adı (ör. `tarama.alanadiniz.com`). Android uygulaması **HTTPS** gerektirir.

Disk ihtiyacı kabaca: sayfa başına 1,5–3 MB (orijinal fotoğraf + işlenmiş görsel + OCR PDF'i).
10.000 sayfa için yaklaşık 20–30 GB ve aynı büyüklükte yedek alanı planlayın.

## 1. Coolify'a kurulum

Hiçbir ortam değişkeni girmen gerekmez. Veritabanı şifresi ve gizli anahtar Coolify tarafından
otomatik üretilir, alan adı otomatik atanır, yönetici hesabı ilk açılışta panelden oluşturulur.

1. Coolify → projeni seç → **+ New** → **Private Repository (with GitHub App)**.
2. Depoyu ve **main** dalını seç.
3. **Build Pack** olarak **Docker Compose** seç. Diğer alanlar varsayılan kalsın
   (Docker Compose Location: `/docker-compose.yml`). **Continue** de.
4. **Deploy** de. İlk derleme 5–10 dakika sürer.
5. Deploy bitince `api` servisine atanan adresi aç (Coolify'da api servisinin **Links** / **Domains**
   alanında görünür).
6. Açılan **İlk kurulum** ekranında adını, e-postanı ve şifreni yazıp **Yönetici hesabını oluştur** de.

> İlk kurulum ekranı yalnızca hiç kullanıcı yokken görünür. Deploy biter bitmez yönetici hesabını
> oluştur; ondan sonra bu ekran bir daha açılmaz.

### Kendi alan adını kullanmak

1. DNS'te `tarama.alanadiniz.com` için sunucunun IP adresine bir **A kaydı** ekle.
   Cloudflare kullanıyorsan SSL/TLS modunu **Full (strict)** yap.
2. Coolify'da **api** servisinin **Domains** alanındaki otomatik adresi sil, yerine şunu yaz:
   ```
   https://tarama.alanadiniz.com:8000
   ```
   Sondaki `:8000` alan adının parçası değildir; Coolify'a uygulamanın içeride 8000 portunu
   dinlediğini söyler. Tarayıcıdaki adres yine `https://tarama.alanadiniz.com` olur.
3. **Save** ve **Redeploy** de.

### Ortam değişkenleri

**Environment Variables** sekmesinde Coolify'ın ürettiği değerler görünür. Hiçbirini değiştirmen
gerekmez.

| Değişken | Açıklama |
|---|---|
| `SERVICE_PASSWORD_64_POSTGRES` | Veritabanı şifresi (otomatik). **İlk kurulumdan sonra değiştirme**; veritabanı bağlantısı kopar. |
| `SERVICE_BASE64_64_SECRETKEY` | Gizli anahtar (otomatik). Değiştirilirse herkesin oturumu kapanır; başka zararı yok. |
| `SERVICE_URL_API_8000` | Atanan adres (otomatik, Domains alanından yönetilir). |
| `BACKUP_INTERVAL_HOURS` | İsteğe bağlı. Otomatik yedek sıklığı (saat), varsayılan 24; `0` kapatır. |
| `BACKUP_KEEP` | İsteğe bağlı. Tutulacak otomatik yedek sayısı, varsayılan 7. |
| `MAX_UPLOAD_MB` | İsteğe bağlı. Tek fotoğrafın en büyük boyutu (MB), varsayılan 25. |

İsteğe bağlı değerleri değiştirirsen kutucuk ayarlarına dokunma; değiştirdikten sonra **Restart** yeterli.

### Sorun çıkarsa

| Belirti | Sebep ve çözüm |
|---|---|
| Adres açılmıyor / 502 Bad Gateway | `api` henüz hazır değil (birkaç dakika bekle) veya alan adı `:8000` olmadan yazılmış. |
| `password authentication failed` | `SERVICE_PASSWORD_64_POSTGRES` ilk kurulumdan sonra değiştirilmiş. Eski değere geri dön. |
| İlk kurulum ekranı yerine giriş ekranı açılıyor | Yönetici zaten oluşturulmuş. Şifreni unuttuysan 4. bölümdeki komutla yeni yönetici oluştur. |

## 2. Yerelde çalıştırma (isteğe bağlı)

Kendi bilgisayarında Docker Desktop ile denemek için:

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build
```

`http://localhost:8000` adresini açıp yönetici hesabını oluştur.

### Kalıcı veriler

| Docker volume | İçerik |
|---|---|
| `pg_data` | Veritabanı (kullanıcılar, belgeler, OCR metinleri) |
| `storage` | Fotoğraflar, işlenmiş sayfalar, OCR PDF'leri, **yedekler** (`backups/`) |
| `redis_data` | İş kuyruğu |

## 3. Android uygulaması

APK GitHub Actions ile otomatik derlenir; ayrıntılar [mobile/README.md](../mobile/README.md).

1. Depo GitHub'a gönderildiğinde **Actions → Android APK** çalışır. Bitince sayfanın altındaki
   **kitap-tarama-apk** dosyasını indirin (ZIP içinde APK).
2. APK'yı telefona aktarıp açın. "Bilinmeyen kaynaklardan yükleme" izni istenirse verin.
3. Uygulama ilk açılışta **sunucu adresini** sorar: `https://tarama.alanadiniz.com`.

APK beklemeden, Android'de Chrome ile paneli açıp menüden **Ana ekrana ekle** de diyebilirsiniz.
Bu durumda da kamera, çevrim dışı kuyruk ve tüm özellikler çalışır.

## 4. Ekip üyeleri

Panel → **Yönetim → Kullanıcılar → Kullanıcı ekle**. Komut satırından yönetici eklemek için
(ör. şifre unutulduysa) Coolify'da `api` servisinin **Terminal** sekmesinde:

```bash
python -m app.cli create-admin --email ad@alanadi.com --name "Ad Soyad"
```

## 5. Yedekleme ve geri yükleme

- Otomatik yedek her 24 saatte bir alınır, son 7 tanesi tutulur (`BACKUP_*` ile değiştirilebilir).
- **Yönetim → Yedekler**: elle yedek alma, indirme, başka sunucudan gelen yedeği yükleme, geri yükleme.
- Yedekler aynı sunucuda durur. **Sunucu arızasına karşı düzenli olarak indirip başka bir yerde saklayın.**
- Yedek tek bir ZIP dosyasıdır: veritabanı kayıtları (`data/*.jsonl`) ve tüm sayfa dosyaları (`files/`).

**Başka sunucuya taşıma:** Yeni sunucuya kurun → ilk yöneticiyle giriş yapın → Yedekler →
"Yedek dosyası yükle" → "Geri yükle". Geri yükleme sonrası eski sunucudaki kullanıcılarla giriş yapılır.

> Geri yükleme yalnızca aynı sürümün yedeğiyle yapılabilir (veritabanı şema sürümü kontrol edilir).
> Güncelleme yaptıysanız önce yeni sürümde yeni bir yedek alın.

## 6. Güncelleme

Coolify'da yeni sürümü **Redeploy** etmeniz yeterlidir; veritabanı değişiklikleri açılışta otomatik
uygulanır. Güncellemeden önce **Yönetim → Yedekler → Şimdi yedekle** önerilir.

## 7. OCR dilleri

İmajda Türkçe, İngilizce, Almanca, Fransızca ve Arapça bulunur. Başka bir dil için `Dockerfile`
içindeki `OCR_LANGS` satırına dil kodunu ekleyip (ör. `rus`, `spa`) yeniden deploy et.
Diller belgenin "Metin dili" listesinde görünür.

## 8. Testler (geliştirici)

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
