# API

Tüm adresler `/api/v1` ile başlar. Giriş gerektiren uçlara `Authorization: Bearer <access_token>`
başlığı gönderilir. Geliştirme ortamında (`ENVIRONMENT=development`) etkileşimli belge: `/api/docs`.
Hata yanıtları `{"detail": "Türkçe açıklama"}` biçimindedir.

## Giriş ve oturum

| Yöntem | Adres | Açıklama |
|---|---|---|
| POST | `/auth/login` | `{email, password}` → `{access_token, refresh_token, expires_in}` |
| POST | `/auth/refresh` | `{refresh_token}` → yeni anahtar çifti |
| GET | `/auth/me` | Oturumdaki kullanıcı |
| POST | `/auth/change-password` | `{current_password, new_password}`; diğer oturumları kapatır |
| POST | `/auth/media-token` | Görsel ve indirme adresleri için 8 saatlik, yalnızca okuma anahtarı: `?t=<anahtar>` |

## Belgeler

| Yöntem | Adres | Açıklama |
|---|---|---|
| POST | `/documents` | `{id?, title, kind?, folder_id?, ocr_language?}`. `id` verilir ve zaten varsa 200 ile mevcut belge döner (çevrim dışı tekrar gönderim). |
| GET | `/documents` | `q` (başlık + sayfa metni), `folder_id`, `unfiled`, `tag_id`, `kind`, `status`, `limit` (≤200), `offset` → `{items, total}` |
| GET | `/documents/{id}` | Belge ve sıralı sayfaları |
| PATCH | `/documents/{id}` | `{title?, kind?, folder_id?, ocr_language?}` — `folder_id: null` klasörden çıkarır |
| PUT | `/documents/{id}/tags` | `{tag_ids: [...]}` |
| DELETE | `/documents/{id}` | Oluşturan veya yönetici |
| POST | `/documents/{id}/reocr` | Tüm sayfaların metnini yeniden okur |
| POST | `/documents/{id}/export` | `{format: "pdf"\|"docx"\|"txt", include_images?}` → iş. Bitince `GET /jobs/{id}/download` |

Belge durumu: `draft` (sayfa yok) → `processing` → `ready` veya `failed`.

## Sayfalar

| Yöntem | Adres | Açıklama |
|---|---|---|
| POST | `/documents/{id}/pages` | multipart: `file`, `client_id?`, `spread?` → `{page, pages, job_id, duplicate}` |
| PUT | `/documents/{id}/pages/order` | `{page_ids: [...]}` — tüm sayfalar yeni sırasıyla |
| GET | `/pages/{id}` | Sayfa bilgisi |
| GET | `/pages/{id}/text` | `{status, text, confidence}` |
| PATCH | `/pages/{id}` | `{corners?, auto_detect?, filter?, rotation?, split_at?, dewarp?}` → `{page, job_id}` |
| DELETE | `/pages/{id}` | Sayfayı siler, kalanlar 1'den yeniden numaralanır |
| GET | `/pages/{id}/image/{tür}` | `original`, `processed`, `thumbnail` (başlık veya `?t=` medya anahtarı) |

**Yükleme:** JPEG, PNG, WEBP, HEIC; en fazla `MAX_UPLOAD_MB`. `client_id` aynı fotoğraf ikinci kez
gelirse yeni sayfa açılmaz (200, `duplicate: true`); önceki işleme başarısızsa yeniden işlenir.
Kitap türündeki belgede `spread` varsayılan olarak açıktır: iki sayfa (sol, sağ) oluşur, `pages` ikisini içerir.

**Düzenleme:**
- `corners`: `[[x,y]×4]` — orijinal fotoğrafın piksel koordinatları (`original_width`×`original_height`),
  döndürme öncesi. Sıra önemsizdir; sunucu sıralar ve sınırlara kırpar.
- `filter`: `color` (varsayılan), `gray`, `bw`, `original`. `rotation`: 0, 90, 180, 270.
- `split_at`: 0,2–0,8 arası cilt çizgisi; `null` otomatik. Yalnızca çift sayfadan gelen sayfalarda.
- Kitapta `corners`, `auto_detect` ve `split_at` diğer yarıya da uygulanır.
- Her düzenlemede `revision` artar; görsel adreslerine `&v=<revision>` eklenerek önbellek yenilenir.

**Sayfa durumu:** `processing`, `ready`, `needs_review` (kenar bulunamadı, tüm fotoğraf kullanıldı), `failed`.
**OCR durumu:** `pending`, `processing`, `done`, `failed`.

## Arşiv

| Yöntem | Adres | Açıklama |
|---|---|---|
| GET | `/folders` | Tüm klasörler (`parent_id`, `document_count`) |
| POST / PATCH / DELETE | `/folders`, `/folders/{id}` | `{name, parent_id?}`. Kendi alt klasörüne taşıma engellenir. |
| GET / POST | `/tags` | `{name, color: "#RRGGBB"}` |
| PATCH / DELETE | `/tags/{id}` | |
| GET | `/search?q=` | Eşleşen belgeler ve sayfa parçaları (`«»` vurgulu), `limit` (≤50), `offset` |

## İşler

| Yöntem | Adres | Açıklama |
|---|---|---|
| GET | `/jobs/{id}` | `{status: queued\|running\|done\|failed, progress, result, error}` |
| GET | `/jobs/{id}/download` | Dışa aktarma dosyası (başlık veya `?t=`) |

## Yönetim (yönetici)

| Yöntem | Adres | Açıklama |
|---|---|---|
| GET / POST | `/users` | Liste / `{email, full_name, password, role}` |
| PATCH | `/users/{id}` | `{full_name?, role?, is_active?, password?}` |
| GET | `/settings` | Oturumsuz: `{app_name, primary_color, ocr_languages}` |
| PUT | `/settings` | `{app_name?, primary_color?}` |
| GET / POST | `/backups` | Liste / yedek al (iş) |
| POST | `/backups/upload` | multipart `file` (ZIP) |
| GET | `/backups/{ad}/download` | Yedeği indir |
| DELETE | `/backups/{ad}` | Yedeği sil |
| POST | `/backups/restore` | `{name, confirm: "GERİ YÜKLE"}` → iş |
| POST | `/system/test-job` | Kuyruk/worker denemesi |

## Sistem

| Yöntem | Adres | Açıklama |
|---|---|---|
| GET | `/health` | Veritabanı ve kuyruk durumu; sorun varsa 503 |

## Hata kodları

| Kod | Anlamı |
|---|---|
| 400 | Geçersiz işlem veya dosya |
| 401 | Oturum yok, geçersiz veya süresi dolmuş |
| 403 | Yetki yok |
| 404 | Bulunamadı |
| 409 | Çakışma (kayıt var / dosya henüz hazır değil) |
| 410 | Dışa aktarma dosyasının süresi dolmuş |
| 413 | Dosya çok büyük |
| 422 | Eksik veya hatalı alan |
| 429 | Çok fazla hatalı giriş |
| 503 | Veritabanı veya kuyruk erişilemiyor |
