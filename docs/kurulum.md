# Kurulum

## Gereksinimler

- Docker ve Docker Compose (Coolify sunucusunda zaten var)
- Önerilen sunucu: **2 çekirdek, 4 GB RAM**. Her ek OCR worker'ı yaklaşık 1 çekirdek ve 0,5–1 GB RAM ister.
- Bir alan adı veya alt alan adı (ör. `tarama.alanadiniz.com`). Android uygulaması **HTTPS** gerektirir.

Disk ihtiyacı kabaca: sayfa başına 1,5–3 MB (orijinal fotoğraf + işlenmiş görsel + OCR PDF'i).
10.000 sayfa için yaklaşık 20–30 GB ve aynı büyüklükte yedek alanı planlayın.

## 1. Gizli değerleri üret

Kuruluma başlamadan önce iki rastgele değer üret ve bir yere not et. Windows'ta **PowerShell**'i
aç, aşağıdaki satırı yapıştırıp Enter'a bas. **İki kez** çalıştır; çıkan iki farklı değerden biri
`SECRET_KEY`, diğeri `POSTGRES_PASSWORD` olacak.

```powershell
$b = New-Object byte[] 48; [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [Convert]::ToBase64String($b).Replace('+','-').Replace('/','_').TrimEnd('=')
```

Python kuruluysa: `python -c "import secrets; print(secrets.token_urlsafe(48))"`
Sunucu terminalinde: `openssl rand -hex 32`

> Şifreleri kendin yazacaksan `@ : / ? # $ %` karakterlerini kullanma; veritabanı bağlantı adresini bozar.
> Yukarıdaki komutlar bu karakterleri üretmez.

## 2. Coolify'a kurulum

### 2.1 Kaynağı oluştur

1. Coolify → projeni seç → **+ New** → **Private Repository (with GitHub App)** (depo gizliyse) veya
   **Public Repository**.
2. Depoyu ve **main** dalını seç.
3. **Build Pack**: **Docker Compose**.
4. **Base Directory**: `/` · **Docker Compose Location**: `/docker-compose.yml`
5. **Continue** de. Coolify compose dosyasını okur ve servisleri listeler: `postgres`, `redis`, `api`, `worker`.

### 2.2 Alan adı

Yalnızca **`api`** servisinin **Domains** alanına alan adını **port ile birlikte** yaz:

```
https://tarama.alanadiniz.com:8000
```

Sondaki `:8000` alan adının parçası değildir; Coolify'a uygulamanın içeride 8000 portunu dinlediğini
söyler. Tarayıcıda adres yine `https://tarama.alanadiniz.com` olur. `postgres`, `redis` ve `worker`
servislerine alan adı **verme**.

DNS'te `tarama.alanadiniz.com` için sunucunun IP adresine bir **A kaydı** olmalı. Cloudflare
kullanıyorsan SSL/TLS modunu **Full (strict)** yap.

### 2.3 Ortam değişkenleri

**Environment Variables** sekmesini aç. Compose dosyasındaki değişkenler listede kendiliğinden görünür;
varsayılanı olanlar dolu gelir. Her değişkenin yanındaki ayarları aşağıdaki tabloya göre yap.

**Kısaca:**
- **Available at Runtime** (çalışma zamanı): **hepsinde işaretli.**
- **Available at Buildtime** (derleme zamanı): **hepsinde işaretsiz.** Tek istisna `OCR_LANGS`.
  Yeni eklenen değişkenlerde bu kutu varsayılan olarak işaretli gelir; kaldır. Gizli değerlerin
  imaja gömülmemesi için önemlidir.
- **Interpolation / Is Literal?**: şifre ve anahtarlarda **Literal** (değer olduğu gibi kullanılsın).
  Diğerlerinde varsayılan kalabilir.
- **Is Multiline?**: **hiçbirinde işaretleme.**

#### Mutlaka doldurulacaklar

| Değişken | Ne yazılacak | Runtime | Buildtime | Literal |
|---|---|:---:|:---:|:---:|
| `SECRET_KEY` | 1. adımda ürettiğin ilk değer (en az 32 karakter) | ✔ | ✘ | ✔ |
| `POSTGRES_PASSWORD` | 1. adımda ürettiğin ikinci değer | ✔ | ✘ | ✔ |
| `INITIAL_ADMIN_EMAIL` | Senin e-postan (ilk yönetici hesabı) | ✔ | ✘ | ✘ |
| `INITIAL_ADMIN_PASSWORD` | Giriş şifren, en az 10 karakter | ✔ | ✘ | ✔ |
| `INITIAL_ADMIN_NAME` | Adın soyadın (ör. `Yusuf ...`) | ✔ | ✘ | ✘ |

#### Varsayılanı uygun olanlar (istersen değiştir)

| Değişken | Varsayılan | Ne işe yarar | Runtime | Buildtime | Literal |
|---|---|---|:---:|:---:|:---:|
| `APP_NAME` | `Kitap Tarama` | İlk açılıştaki uygulama adı (sonra panelden değişir) | ✔ | ✘ | ✘ |
| `ENVIRONMENT` | `production` | `production` kalmalı | ✔ | ✘ | ✘ |
| `POSTGRES_USER` | `tarama` | Veritabanı kullanıcısı | ✔ | ✘ | ✘ |
| `POSTGRES_DB` | `tarama` | Veritabanı adı | ✔ | ✘ | ✘ |
| `ACCESS_TOKEN_MINUTES` | `30` | Oturum anahtarı süresi (dakika) | ✔ | ✘ | ✘ |
| `REFRESH_TOKEN_DAYS` | `30` | Kaç gün giriş yapmadan oturum açık kalır | ✔ | ✘ | ✘ |
| `BACKUP_INTERVAL_HOURS` | `24` | Otomatik yedek sıklığı (saat); `0` kapatır | ✔ | ✘ | ✘ |
| `BACKUP_KEEP` | `7` | Tutulacak otomatik yedek sayısı | ✔ | ✘ | ✘ |
| `EXPORT_KEEP_DAYS` | `7` | İndirilen PDF/DOCX dosyalarının sunucuda kalma süresi (gün) | ✔ | ✘ | ✘ |
| `MAX_UPLOAD_MB` | `25` | Tek fotoğrafın en büyük boyutu (MB) | ✔ | ✘ | ✘ |
| `API_WORKERS` | `2` | API süreç sayısı | ✔ | ✘ | ✘ |
| `WORKER_REPLICAS` | `1` | Aynı anda işlenen sayfa sayısı. Her biri ~1 çekirdek, ~0,5–1 GB RAM | ✔ | ✘ | ✘ |
| `CORS_ORIGINS` | boş | Boş bırak (panel ve Android uygulaması için gerekmez) | ✔ | ✘ | ✘ |
| `OCR_LANGS` | `tur eng` | Kurulacak OCR dilleri, boşlukla ayrılmış (ör. `tur eng deu ara`) | ✔ | **✔** | ✘ |

`OCR_LANGS` imaj derlenirken kullanıldığı için **Buildtime işaretli** olmalı. Değiştirirsen yeniden
**Deploy** gerekir.

### 2.4 Kalıcı depolama

Coolify compose dosyasındaki `pg_data`, `redis_data` ve `storage` disklerini kendiliğinden oluşturur.
Bir şey yapmana gerek yok. Bu disklerdeki veriler yeniden deploy'da silinmez.

### 2.5 Yayına al

1. **Deploy** de. İlk derleme 5–10 dakika sürebilir (web paneli derlenir, OCR kurulur).
2. Logların sonunda `api` servisi **healthy** olmalı.
3. Kontrol: `https://tarama.alanadiniz.com/api/v1/health` → `{"status":"ok",...}`
4. `https://tarama.alanadiniz.com` adresini aç, `INITIAL_ADMIN_EMAIL` ve `INITIAL_ADMIN_PASSWORD` ile giriş yap.
5. Panelde **Hesap → Şifre değiştir** ile şifreni değiştir. Sonra Coolify'da `INITIAL_ADMIN_PASSWORD`
   değerini silebilirsin (yönetici zaten oluştu; bu değer bir daha kullanılmaz).

### Sorun çıkarsa

| Belirti | Sebep ve çözüm |
|---|---|
| `api` logunda `SECRET_KEY eksik veya kısa` | `SECRET_KEY` boş veya 32 karakterden kısa. Runtime işaretli mi? |
| `postgres` açılmıyor: `superuser password is not specified` | `POSTGRES_PASSWORD` boş veya Runtime işaretsiz. |
| `password authentication failed` | `POSTGRES_PASSWORD` ilk kurulumdan sonra değiştirilmiş. Eski değere geri dön. |
| Alan adı açılmıyor / 502 Bad Gateway | Alan adı `api` servisine `:8000` ile yazılmamış veya `api` henüz healthy değil. |
| Giriş yapılamıyor | İlk yönetici yalnızca **hiç kullanıcı yokken** oluşur; `INITIAL_ADMIN_*` sonradan değiştirilirse etkisi olmaz. Şifre sıfırlama: 5. bölüm. |

## 3. Yerelde çalıştırma (isteğe bağlı)

Kendi bilgisayarında Docker Desktop ile denemek için:

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

`.env` dosyasını Not Defteri ile açıp en azından `POSTGRES_PASSWORD`, `SECRET_KEY`,
`INITIAL_ADMIN_EMAIL` ve `INITIAL_ADMIN_PASSWORD` değerlerini yaz, sonra:

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build
```

Panel: `http://localhost:8000`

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
(ör. şifre unutulduysa) Coolify'da `api` servisinin **Terminal** sekmesinde:

```bash
python -m app.cli create-admin --email ad@alanadi.com --name "Ad Soyad"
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

İmajda Türkçe ve İngilizce bulunur. Başka dil için Coolify'da `OCR_LANGS` değişkenini değiştir
(ör. `tur eng deu ara ota` — Almanca, Arapça, Osmanlıca), **Buildtime işaretli** olsun ve yeniden
**Deploy** et. Eklenen diller belgenin "Metin dili" listesinde görünür.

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
