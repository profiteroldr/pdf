# Android uygulaması

Uygulama, web paneliyle aynı kodu kullanır (`web/`). Capacitor bu kodu bir Android uygulamasına
sarar ve telefonun kamerasına erişim sağlar. Android projesi bu klasördedir (`mobile/android`).

Uygulamaya özel davranışlar:
- İlk açılışta sunucu adresi sorulur (ör. `https://tarama.alanadiniz.com`). Sunucu **HTTPS** olmalıdır.
- Fotoğraflar telefonun kamera uygulamasıyla çekilir; galeriden çoklu seçim yapılabilir.
- İnternet yokken çekilen fotoğraflar telefonda saklanır, bağlantı gelince gönderilir.

## APK'yı GitHub Actions ile derleme (önerilen)

Bilgisayarınıza Android Studio kurmanız gerekmez.

1. Projeyi GitHub'a gönderin. `web/` veya `mobile/` değiştiğinde **Actions → Android APK** çalışır;
   Actions sekmesinden **Run workflow** ile elle de başlatabilirsiniz.
2. İş bitince (5–10 dakika) sayfanın altındaki **Artifacts → kitap-tarama-apk** dosyasını indirin.
3. `v1.0.0` gibi bir etiket (tag) gönderirseniz APK ayrıca **Releases** sayfasına eklenir:
   ```bash
   git tag v1.0.0 && git push origin v1.0.0
   ```

### İmzalı sürüm

İmza anahtarı tanımlı değilse **test (debug) APK'sı** üretilir. Bu APK kurulup kullanılabilir; ancak
her derleme farklı bir test anahtarıyla imzalanabildiği için güncellemede eski uygulamayı silmeniz
gerekebilir (telefondaki bekleyen fotoğraflar silinir). Kalıcı kullanım için bir kez imza anahtarı
oluşturun:

```bash
keytool -genkeypair -v -keystore kitap-tarama.jks -alias kitaptarama \
  -keyalg RSA -keysize 2048 -validity 10000
base64 -w0 kitap-tarama.jks > kitap-tarama.jks.b64     # macOS: base64 -i kitap-tarama.jks
```

GitHub → depo → **Settings → Secrets and variables → Actions → New repository secret**:

| Ad | Değer |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | `kitap-tarama.jks.b64` dosyasının içeriği |
| `ANDROID_KEYSTORE_PASSWORD` | Anahtar deposu şifresi |
| `ANDROID_KEY_ALIAS` | `kitaptarama` |
| `ANDROID_KEY_PASSWORD` | Anahtar şifresi |

> `kitap-tarama.jks` dosyasını ve şifrelerini güvenli bir yerde saklayın. Kaybolursa aynı uygulamaya
> güncelleme yayınlanamaz; uygulamanın silinip yeniden kurulması gerekir. Bu dosyayı asla depoya koymayın.

## Telefona kurulum

1. APK'yı telefona aktarın (e-posta, Drive, USB) ve dosyaya dokunun.
2. "Bilinmeyen uygulamaları yükle" izni istenirse, dosyayı açtığınız uygulama için izin verin.
3. Kurulumdan sonra uygulamayı açın, sunucu adresini ve giriş bilgilerinizi yazın.

## Yerelde derleme (isteğe bağlı)

Android Studio ve JDK 21 kurulu bir bilgisayarda:

```bash
cd web
npm ci
npm run android:sync          # web kodunu derler ve Android projesine kopyalar
npx cap open android          # Android Studio'da açar → Run veya Build → Build APK
```

## Uygulama kimliği ve sürüm

- Paket adı: `com.kitaptarama.app` (`web/capacitor.config.ts` ve `mobile/android/app/build.gradle`).
- Sürüm numarası GitHub Actions'ta otomatik artar (`KT_VERSION_CODE`, `KT_VERSION_NAME`).
