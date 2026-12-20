# Sürüm notları

## 1.1.0 — Basit kurulum

- Coolify'da **ortam değişkeni girmeden** kurulum: veritabanı şifresi ve gizli anahtar Coolify
  tarafından otomatik üretilir, alan adı otomatik atanır ve 8000 portuna yönlendirilir.
- Yönetici hesabı, site ilk açıldığında panelden oluşturulur (**İlk kurulum** ekranı).
- OCR dilleri imaja hazır gelir: Türkçe, İngilizce, Almanca, Fransızca, Arapça. Derleme ayarı gerekmez.
- Yerel deneme tek komutla, `.env` dosyası olmadan çalışır.

## 1.0.1

- Coolify kurulumu adım adım yazıldı: her ortam değişkeni için ne yazılacağı ve Runtime / Buildtime /
  Literal ayarları (docs/kurulum.md → 2.3).
- `docker-compose.yml` tüm değişkenleri açıkça listeliyor; Coolify bunları kendiliğinden gösteriyor.
- `SECRET_KEY` eksikse açık bir Türkçe hata mesajı veriliyor.
- `OCR_LANGS` ile ek OCR dilleri Coolify'dan seçilebiliyor.

## 1.0.0

Tüm aşamalar tamamlandı.

| Aşama | Kapsam |
|---|---|
| 0 — Temel | Docker altyapısı, veritabanı, giriş ve roller, iş kuyruğu |
| 1 — Tarama hattı | Kenar algılama (~1 piksel), perspektif ve gerçek oran düzeltme, gölge giderme, filtreler |
| 2 — OCR ve çıktılar | Türkçe OCR, aranabilir PDF, DOCX, TXT |
| 3 — Web paneli | Arşiv, klasör, etiket, Türkçe tam metin arama, sayfa düzenleyici, yönetim |
| 4 — Android | Capacitor uygulaması, çevrim dışı kuyruk, GitHub Actions ile APK; PWA |
| 5 — Kitap modu | Çift sayfa ayırma, cilt çizgisi bulma, kıvrım düzeltme |
| 6 — Yayın ve bakım | Tek imaj, Coolify rehberi, otomatik yedek, geri yükleme, kullanım kılavuzu |

### Doğrulama

- Sunucu: 107 otomatik test (gerçek PostgreSQL, Redis ve Tesseract ile).
- Panel: gerçek Chrome'da 12 adımlı uçtan uca test (`web/e2e/panel.mjs`): giriş, yükleme, OCR,
  köşe düzenleme, PDF, arama, kitap modu, yönetim, telefon görünümü, çevrim dışı kuyruk.
- Görüntü işleme testleri sentetik ama fiziksel olarak doğru fotoğraflarla yapıldı (3B izdüşüm,
  gölge, gürültü, kıvrık kitap). Gerçek telefon fotoğraflarıyla ayar yapılması önerilir.

### Bilinen sınırlar

- Beyaz kâğıt çok açık renkli zeminde kenarı bulunamaz → sayfa "Kontrol et" olur.
- Kıvrım düzeltme sayfanın üst/alt kenarına dayanır; kenarları görünmeyen (çok yakından çekilmiş)
  kitap sayfalarında uygulanmaz.
- Android APK'sı bu geliştirme ortamında derlenemedi (Android SDK yok); GitHub Actions'ta derlenir.
  Docker imajı da bu ortamda derlenemedi; bileşenleri ayrı ayrı doğrulandı.

## Sonraki adımlar için fikirler

- OCR metnini panelden düzeltme
- Belgeyi bağlantı ile paylaşma (oturumsuz, süreli)
- iOS uygulaması (aynı Capacitor projesine `ios` platformu eklenerek)
- El yazısı ve tablo tanıma için daha güçlü OCR motoru
