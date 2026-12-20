# Mimari

## Bileşenler

```
 Android uygulaması ─┐   (aynı React kodu)            ┌─> PostgreSQL (kayıtlar, OCR metni, arama dizini)
 Web paneli (tarayıcı)┴─> api: FastAPI + panel ───────┤
                               │ iş kimliği           └─> Dosya deposu /data (fotoğraflar, PDF'ler, yedekler)
                               v
                         Redis kuyruğu ──> worker: görüntü işleme, OCR, dışa aktarma, yedek
                                            └ zamanlayıcı (ayrı süreç): otomatik yedek, eski dosya temizliği
```

- **api**: Giriş, belgeler, dosya yükleme, arama. Ağır iş yapmaz; işi kuyruğa bırakıp hemen yanıt verir.
  Web panelini de aynı adresten sunar (tek alan adı, CORS gerekmez).
- **worker**: Kuyruktaki işleri sırayla çalıştırır. Sayısı `WORKER_REPLICAS` ile ayarlanır; OCR sunucunun
  tüm işlemcisini kilitlemez (Tesseract tek iş parçacığıyla çalıştırılır).
- **Zamanlayıcı**: Worker içinde **ayrı bir süreç** olarak çalışır (iş parçacığı değil). RQ her işi
  `fork` ile çalıştırdığından, iş parçacığı kullanımı fork anında kilitlerin kopyalanmasına ve işlerin
  donmasına yol açar. Birden fazla worker olsa da Redis kilidiyle yedek tek kez alınır.
- **Redis**: Yalnızca iş kuyruğu ve giriş denemesi sayacı. Diske yazacak şekilde ayarlı.
- **PostgreSQL**: Tüm kayıtlar ve Türkçe tam metin arama dizini (GIN).
- **Dosya deposu**: Veritabanında yalnızca göreli yollar tutulur (`app/storage.py`); ileride
  S3/MinIO'ya geçiş tek modülü değiştirmekle yapılabilir.

İşlerin durumu Redis'te değil veritabanında (`jobs`) tutulur. Redis yeniden başlasa bile hangi işin
bittiği, hangisinin hata verdiği kaybolmaz.

## Sayfa işleme hattı

1. **Yükleme** (`POST /documents/{id}/pages`): Dosya içeriği çözülerek doğrulanır, telefonun yön
   bilgisi (EXIF) uygulanır, `originals/` altına standart JPEG olarak yazılır, sayfa kaydı açılır ve
   `process_page` işi kuyruğa girer. Kitapta tek fotoğraftan iki sayfa kaydı (sol, sağ) açılır; ikisi
   aynı orijinali kullanır.
2. **İşleme** (`process_page`): kenar algılama → perspektif düzeltme → (kitapta) kıvrım düzeltme ve
   ikiye ayırma → filtre → döndürme → işlenmiş görsel + küçük görsel. Ardından `ocr_page` işi kuyruğa girer.
3. **OCR** (`ocr_page`): Tesseract tek çalıştırmada metni, kelime güvenlerini ve görünmez metin katmanlı
   tek sayfalık PDF'i üretir. Metin aramaya hazırlanır (aşağıda).
4. **Dışa aktarma** (`export_document`): PDF için sayfa PDF'leri birleştirilir (OCR tekrar çalışmaz);
   DOCX ve TXT metinden üretilir. Eksik OCR varsa önce tamamlanır. Dosyalar `EXPORT_KEEP_DAYS` gün saklanır.

**Revizyon:** Kullanıcı bir sayfayı her düzenlediğinde `revision` artar ve yeni iş kuyruğa girer.
Kuyruktaki eski iş çalıştığında revizyonun değiştiğini görür ve hiçbir şey yazmadan çıkar. Dosya
adları revizyon içerir (`processed_r3.jpg`, `ocr_r3.pdf`); eski dosyalar yenisi kaydedildikten sonra silinir.

### Kenar algılama (`app/imaging.py`)

1. Fotoğraf 1000 piksele küçültülür; morfolojik kapama ile yazılar silinip kâğıt düz bir yüzeye dönüşür.
2. Birden fazla yöntemle aday dörtgen üretilir (iki eşikte Canny kenarları, Otsu parlaklık eşiği).
3. Adaylar elenir: dışbükey, açılar 35–145°, alan en az %8, görüntü sınırının en fazla bir kenarına yapışık.
4. **Kenar desteği:** Dörtgenin her kenarı boyunca içi ile dışı arasında gerçek bir parlaklık farkı olmalı.
   Amaç: yanlış köşe vermektense "bulunamadı" demek. Yanlış kırpılmış sayfa fark edilmeyebilir;
   `needs_review` ise görünür.
5. Kalan en büyük aday tam çözünürlükte hassaslaştırılır (kenar boyunca 80 noktaya doğru oturtma).

Testlerde 3000×4000 fotoğrafta köşe hatası ~1 pikseldir. **Bilinen sınır:** beyaz kâğıt çok açık renkli
zeminde (yaklaşık 15 gri seviyeden az fark) bulunamaz; sayfa `needs_review` olur.

### Gerçek sayfa oranı

Eğik çekilen sayfanın kenar uzunluklarını ölçmek oranı bozar. Zhang–He (2007) yöntemiyle kamera odak
uzaklığı dörtgenin kaçış noktalarından hesaplanır ve sayfa gerçek oranında açılır. Tek eksende eğik
çekimde odak hesaplanamaz; telefon kameraları için tipik değer kullanılır.

### Kitap modu

- **Köşeler:** Cilt gölgesi iki sayfayı ayrı parçalar gibi gösterebildiği için kâğıt bölgelerinin
  birleşimi de hesaplanır; dörtgen yalnızca tek sayfayı kapsıyorsa birleşim kullanılır.
- **Cilt çizgisi:** Sırasıyla (1) cilt gölgesi, (2) kıvrık üst kenarın en derin noktası, (3) ortadaki
  yazısız boşluğun ortası. Kullanıcı düzenleyicide elle değiştirebilir.
- **Kıvrım düzeltme:** Her sayfa yarısında kâğıdın üst ve alt kenarına eğri oturtulur; her sütun bu iki
  eğri düz çizgi olacak şekilde yeniden örneklenir. Testlerde çok kıvrık sayfada OCR güveni %71'den %96'ya çıktı.
- Köşeler ve cilt çizgisi sol ve sağ sayfa için ortaktır; filtre, döndürme ve kıvrım düzeltme sayfaya özeldir.

### Filtreler

| Filtre | Yöntem | Çıktı |
|---|---|---|
| `color` | Her kanalda zemin parlaklığı tahmin edilip bölünür: gölge ve sarılık gider, renkler kalır | JPEG |
| `gray` | Aynı gölge giderme, gri tonlama | JPEG |
| `bw` | Gölge giderme + uyarlamalı eşik | PNG |
| `original` | Yalnızca düzeltme | JPEG |

## Türkçe arama

- OCR metni `search_text` sütununda normalleştirilir: Türkçe küçük harf (I→ı, İ→i), şapkasız
  (â→a) ve ayrıca Türkçe karaktersiz hâli eklenir.
- Sorgu üç yolla eşleşir: (1) PostgreSQL `turkish` kök bulma, (2) kelime başı (`kitap` → `kitaplarımızdan`),
  (3) ses düşmesi (`şehir` → `şehr-i`). Tırnak ve eksi işaretli sorgularda yalnızca tam kelime araması yapılır.
- Sonuçlarda eşleşen yerler `«»` ile işaretlenir; veritabanı vurgulayamazsa (ör. Türkçe karaktersiz
  sorgu) uygulama kendi vurgulamasını yapar.

## Mobil ve çevrim dışı

- Android uygulaması web panelinin Capacitor ile sarılmış hâlidir; kamera için `@capacitor/camera`.
- **Gönderim kuyruğu** (`web/src/queue.ts`): fotoğraflar IndexedDB'de saklanır; bağlantı gelince,
  30 saniyede bir ve uygulama açılınca sırayla gönderilir.
- **Tekrar gönderime dayanıklılık:** Her fotoğrafın (`client_id`) ve çevrim dışı açılan belgenin
  kimliğini uygulama üretir. Sunucu aynı kimlik tekrar gelirse yeni kayıt açmaz. Bağlantı yarıda kopsa
  da çift sayfa veya çift belge oluşmaz.
- Web panelinde service worker uygulama kabuğunu önbelleğe alır; telefonda "Ana ekrana ekle" ile
  uygulama gibi açılır.

## Yedekleme

- Yedek tek ZIP: `manifest.json` (sürüm, şema sürümü, kayıt sayıları), `data/<tablo>.jsonl`, `files/`.
  Fotoğraflar sıkıştırılmadan eklenir (zaten sıkıştırılmışlar). İş geçmişi ve dışa aktarmalar yedeklenmez.
- Geri yükleme: şema sürümü kontrol edilir → veritabanı tek işlemde boşaltılıp doldurulur → dosyalar
  önce geçici klasöre açılır, sonra eskilerle değiştirilir. ZIP içindeki yollar depo dışına çıkamaz.

## Veri modeli

| Tablo | Amaç |
|---|---|
| `users` | Ekip üyeleri. Roller: `admin`, `member`. `token_version` ile oturum iptali. |
| `folders` | İç içe klasörler. Üst klasör silinince alt klasörler silinir, belgeler klasörsüz kalır. |
| `documents` | Belge veya kitap (`kind`), OCR dili, durum: `draft → processing → ready / failed`. |
| `pages` | Sıralı sayfalar: köşeler, filtre, döndürme, kitap ayarları, revizyon, `client_id`, OCR metni ve güveni. |
| `tags`, `document_tags` | Etiketler (HEX renk). |
| `jobs` | İşlerin türü, parametreleri, durumu, ilerlemesi, sonucu, hatası. |
| `app_settings` | Uygulama adı, ana renk. |

Durum alanları metin + CHECK kısıtıdır. Kimlikler UUID'dir (çevrim dışı kimlik üretimi için).

## Güvenlik

- Şifreler **Argon2** ile saklanır; en az 10 karakter.
- Oturum: kısa ömürlü erişim anahtarı (30 dk) + yenileme anahtarı (30 gün). Şifre değişince veya hesap
  kapatılınca `token_version` artar ve tüm cihazlardaki oturumlar anında geçersiz olur.
- Görseller `<img>` ile gösterilebilsin diye ayrı, **yalnızca okuma** yetkili 8 saatlik medya anahtarı
  kullanılır; bu anahtarla API'nin geri kalanına erişilemez.
- Aynı e-posta + IP için 10 hatalı girişten sonra 15 dakika kilit. Kullanıcı yoksa da şifre kontrolü
  yapılır; yanıt süresinden e-posta varlığı anlaşılmaz.
- Sistemde her zaman en az bir aktif yönetici kalır. Silme yetkisi: belgeyi oluşturan veya yönetici.
- Yüklenen dosyalar içerikleri çözülerek doğrulanır; 60 megapikselden büyük görseller reddedilir.
- OCR dili kod olarak doğrulanır (komut enjeksiyonuna karşı); Tesseract kabuk kullanılmadan çağrılır.
- Dosya yolları depo dışına çıkamaz. Yedek adları sabit kalıba uymak zorundadır.
- Canlı ortamda API belgesi kapalıdır. Veritabanı ve Redis dışarıya port açmaz. Konteynerler root
  olmayan kullanıcıyla çalışır.
