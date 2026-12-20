# Web paneli

React + TypeScript + Vite. Aynı kod Android uygulamasında da çalışır (`../mobile`).

```bash
npm ci
npm run dev          # http://localhost:5173 — API isteklerini http://localhost:8000'e yönlendirir
npm run build        # tür kontrolü + dist/ klasörüne derleme
API_URL=http://sunucu:8000 npm run dev   # başka bir API'ye bağlanmak için
```

Canlıda panel API ile aynı adresten sunulur: Docker imajı `dist/` klasörünü `/app/web` altına koyar.

| Dosya | Görev |
|---|---|
| `src/api.ts` | Sunucu istekleri, oturum yenileme, görsel bağlantıları için medya anahtarı |
| `src/queue.ts` | Çevrim dışı gönderim kuyruğu (IndexedDB) |
| `src/capture.ts` | Kamera / dosya seçimi (uygulamada telefon kamerası, web'de tarayıcı) |
| `src/pages/` | Ekranlar: Arşiv, Belge, Sayfa düzenleyici, Tarama, Arama, Hesap, Yönetim |
| `e2e/panel.mjs` | Tarayıcıda uçtan uca test (bkz. docs/kurulum.md) |

Ana renk ve uygulama adı panelden (Yönetim → Görünüm) değiştirilir; CSS'te `--primary` değişkeni kullanılır.
