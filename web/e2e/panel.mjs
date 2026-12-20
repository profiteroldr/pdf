// Panelin uçtan uca testi (gerçek tarayıcıda).
//
// Kullanım:
//   BASE_URL=http://localhost:8000 E2E_EMAIL=... E2E_PASSWORD=... E2E_IMAGES=/klasor \
//   CHROME=/usr/bin/google-chrome node e2e/panel.mjs
//
// E2E_IMAGES klasöründe sayfa1.jpg, sayfa2.jpg (belge) ve kitap.jpg (çift sayfa) olmalı.
// Ekran görüntüleri E2E_OUT klasörüne (varsayılan ./e2e-sonuc) kaydedilir.

import { mkdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";

const BASE = process.env.BASE_URL || "http://localhost:8000";
const EMAIL = process.env.E2E_EMAIL;
const PASSWORD = process.env.E2E_PASSWORD;
const IMAGES = process.env.E2E_IMAGES;
const OUT = process.env.E2E_OUT || "e2e-sonuc";
mkdirSync(OUT, { recursive: true });

const steps = [];
function ok(name) {
  steps.push(name);
  console.log(`✓ ${name}`);
}

const browser = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const context = await browser.newContext({ viewport: { width: 1360, height: 900 }, locale: "tr-TR", acceptDownloads: true });
const page = await context.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => m.type() === "error" && !/40[14]|ERR_INTERNET_DISCONNECTED/.test(m.text()) && errors.push(m.text()));
const shot = (name) => page.screenshot({ path: join(OUT, `${name}.png`), fullPage: false });

async function waitFor(fn, timeout = 90_000, label = "koşul") {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if (await fn()) return;
    await page.waitForTimeout(700);
  }
  throw new Error(`Zaman aşımı: ${label}`);
}

try {
  // 0) İlk kurulum: hiç kullanıcı yoksa yönetici hesabı panelden oluşturulur
  await page.goto(`${BASE}/`);
  await page.waitForURL(/\/giris/);
  await page.getByRole("button", { name: /Giriş yap|Yönetici hesabını oluştur/ }).waitFor();
  if (await page.getByRole("button", { name: "Yönetici hesabını oluştur" }).count()) {
    await shot("00-ilk-kurulum");
    await page.getByLabel("Ad soyad").fill("Yusuf Test");
    await page.getByLabel("E-posta").fill(EMAIL);
    await page.getByLabel(/^Şifre \(en az/).fill(PASSWORD);
    await page.getByLabel("Şifre (tekrar)").fill(PASSWORD);
    await page.getByRole("button", { name: "Yönetici hesabını oluştur" }).click();
    await page.getByRole("heading", { name: "Tüm belgeler" }).waitFor();
    ok("İlk kurulum: yönetici hesabı panelden oluşturuldu");
    await page.evaluate(() => localStorage.clear());
    await page.goto(`${BASE}/`);
  }

  // 1) Giriş
  await page.waitForURL(/\/giris/);
  await page.getByLabel("E-posta").fill(EMAIL);
  await page.getByLabel("Şifre").fill("yanlis-sifre-1");
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await page.getByText("E-posta veya şifre hatalı.").waitFor();
  await page.getByLabel("Şifre").fill(PASSWORD);
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await page.getByRole("heading", { name: "Tüm belgeler" }).waitFor();
  await shot("01-arsiv-bos");
  ok("Giriş (hatalı şifre uyarısı + başarılı giriş)");

  // 2) Klasör ve belge oluştur
  page.once("dialog", (d) => d.accept("Sözleşmeler"));
  await page.getByTitle("Yeni klasör").click();
  await page.getByRole("button", { name: "Sözleşmeler" }).waitFor();
  await page.getByRole("button", { name: "+ Yeni belge" }).click();
  await page.getByLabel("Başlık").fill("Kira sözleşmesi 2026");
  await page.getByRole("dialog").getByLabel("Klasör").selectOption({ label: "Sözleşmeler" });
  await page.getByRole("button", { name: "Oluştur", exact: true }).click();
  await page.waitForURL(/\/belge\//);
  ok("Klasör ve belge oluşturma");

  // 3) Görsel yükle (dosya seçici)
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "+ Görsel ekle" }).click();
  await (await chooser).setFiles([join(IMAGES, "sayfa1.jpg"), join(IMAGES, "sayfa2.jpg")]);
  await waitFor(async () => (await page.locator(".page-card:not(.queued)").count()) === 2, 60_000, "2 sayfa");
  await waitFor(
    async () =>
      (await page.locator(".page-card img.thumb").count()) === 2 &&
      (await page.locator(".page-badges .badge").count()) === 0,
    120_000,
    "işleme ve OCR",
  );
  await shot("02-belge-sayfalar");
  ok("Görsel yükleme → işleme → OCR (rozetler kayboldu, küçük görseller geldi)");

  // 4) Etiket ekle (yeni etiket)
  page.once("dialog", (d) => d.accept("Önemli"));
  await page.getByLabel("Etiket ekle").selectOption("__yeni__");
  await page.locator(".prop-tags .tag-chip", { hasText: "Önemli" }).waitFor();
  ok("Belgeye yeni etiket ekleme");

  // 5) Sayfa sırasını değiştir (ok düğmesi)
  const firstBefore = await page.locator(".page-card .page-link").first().getAttribute("href");
  await page.getByRole("button", { name: "Arkaya al" }).first().click();
  await waitFor(async () => (await page.locator(".page-card .page-link").nth(1).getAttribute("href")) === firstBefore, 10_000, "sıralama");
  ok("Sayfa sıralama");

  // 6) Sayfa düzenleyici: köşe sürükle, uygula, filtre değiştir, metin sekmesi
  await page.locator(".page-card .page-link").first().click();
  await page.waitForURL(/\/sayfa\//);
  await page.locator(".corner-editor img").waitFor();
  await page.locator(".preview img").waitFor();
  await page.waitForTimeout(500);
  await shot("03-duzenleyici");
  const handle = page.locator(".corner-editor .handle").first();
  const box = await handle.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + 40, box.y + 30, { steps: 6 });
  await page.mouse.up();
  await page.getByRole("button", { name: "Uygula" }).click();
  await waitFor(async () => (await page.locator(".preview img").count()) === 1 && (await page.locator(".editor-head .badge.info").count()) === 0, 60_000, "yeniden işleme");
  await page.getByRole("button", { name: "Köşeleri otomatik bul" }).click();
  await waitFor(async () => (await page.locator(".editor-head .badge.info").count()) === 0 && (await page.locator(".preview img").count()) === 1, 60_000, "otomatik algılama");
  await page.getByRole("button", { name: "Siyah-beyaz" }).click();
  await waitFor(async () => (await page.locator(".preview img").count()) === 1 && (await page.locator(".editor-head .badge.info").count()) === 0, 60_000, "filtre");
  await waitFor(async () => (await page.locator(".editor-head .badge", { hasText: "Metin hazır" }).count()) === 1, 90_000, "OCR (bw)");
  await shot("04-siyah-beyaz");
  await page.getByRole("button", { name: /^Metin/ }).click();
  await page.locator(".ocr-text").waitFor();
  const text = await page.locator(".ocr-text").innerText();
  if (!text.includes("çarşının")) throw new Error("OCR metni beklenen kelimeyi içermiyor: " + text.slice(0, 200));
  await shot("05-metin");
  ok("Düzenleyici: köşe sürükleme, otomatik algılama, filtre, Türkçe metin");

  // 7) Dışa aktarma (PDF indir)
  await page.getByRole("link", { name: /Kira sözleşmesi 2026/ }).click();
  await page.waitForURL(/\/belge\//);
  const dl = page.waitForEvent("download", { timeout: 120_000 });
  await page.getByRole("button", { name: "PDF (aranabilir)" }).click();
  const download = await dl;
  const pdfPath = join(OUT, "disa-aktarma.pdf");
  await download.saveAs(pdfPath);
  if (statSync(pdfPath).size < 10_000) throw new Error("PDF çok küçük");
  // Not: Bazı test Chrome sürümleri Türkçe karakterli dosya adlarını "download" olarak gösterir;
  // sunucu doğru Content-Disposition başlığını gönderir (testler backend'de).
  ok(`PDF dışa aktarma (${Math.round(statSync(pdfPath).size / 1024)} KB)`);

  // 8) Arama
  await page.getByLabel("Belgelerde ara").first().fill("sehir");
  await page.getByLabel("Belgelerde ara").first().press("Enter");
  await page.waitForURL(/\/ara\?q=/);
  await page.locator(".result").first().waitFor();
  const marks = await page.locator(".hit mark").count();
  if (!marks) throw new Error("Arama vurgusu yok");
  await shot("06-arama");
  ok("Türkçe karaktersiz arama ('sehir' → 'şehri') ve vurgulama");

  // 9) Kitap: çift sayfa yükleme
  await page.goto(`${BASE}/`);
  await page.getByRole("button", { name: "+ Yeni belge" }).click();
  await page.getByLabel("Başlık").fill("Deneme kitabı");
  await page.getByRole("button", { name: "Kitap (çift sayfa)" }).click();
  await page.getByRole("button", { name: "Oluştur", exact: true }).click();
  await page.waitForURL(/\/belge\//);
  const chooser2 = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "+ Görsel ekle" }).click();
  await (await chooser2).setFiles([join(IMAGES, "kitap.jpg")]);
  await waitFor(async () => (await page.locator(".page-card img.thumb").count()) === 2 && (await page.locator(".page-badges .badge").count()) === 0, 120_000, "kitap sayfaları");
  const labels = await page.locator(".page-no small").allInnerTexts();
  if (labels.join() !== " sol, sağ") throw new Error("Sol/sağ sayfa etiketleri yanlış: " + labels);
  await shot("07-kitap");
  await page.locator(".page-card .page-link").first().click();
  await page.locator(".corner-editor .split-line").waitFor();
  await page.locator(".preview img").waitFor();
  await page.waitForTimeout(500);
  await shot("08-kitap-duzenleyici");
  ok("Kitap modu: tek fotoğraftan sol ve sağ sayfa, cilt çizgisi düzenleyicide");

  // 10) Yönetim: kullanıcı ekle, ana renk değiştir, yedek al
  await page.goto(`${BASE}/yonetim`);
  await page.getByRole("button", { name: "+ Kullanıcı ekle" }).click();
  await page.getByLabel("Ad soyad").fill("Ayşe Yılmaz");
  await page.getByRole("dialog").getByLabel("E-posta").fill("ayse@example.com");
  await page.getByLabel(/Şifre \(en az/).fill("ayse-sifre-123");
  await page.getByRole("button", { name: "Kaydet" }).click();
  await page.getByRole("cell", { name: "ayse@example.com" }).waitFor();
  await page.getByRole("button", { name: "Görünüm" }).click();
  await page.getByLabel("HEX renk kodu").fill("#0F766E");
  await page.getByLabel("HEX renk kodu").blur();
  await page.getByRole("button", { name: "Kaydet" }).click();
  await waitFor(async () => (await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--primary").trim())) === "#0F766E", 10_000, "renk");
  await page.getByRole("button", { name: "Yedekler" }).click();
  await page.getByRole("button", { name: "Şimdi yedekle" }).click();
  await page.locator("td", { hasText: /^yedek-/ }).first().waitFor({ timeout: 120_000 });
  await shot("09-yedekler");
  ok("Yönetim: kullanıcı ekleme, ana rengi HEX ile değiştirme, yedek alma");

  // 11) Telefon görünümü
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${BASE}/`);
  await page.locator(".doc-card").first().waitFor();
  await page.waitForTimeout(600);
  await shot("10-telefon-arsiv");
  await page.locator(".bottomnav").getByRole("link", { name: /Tara/ }).click();
  await page.getByRole("button", { name: "Taramaya başla" }).waitFor();
  await page.getByRole("button", { name: "Taramaya başla" }).click();
  await page.getByRole("button", { name: "Fotoğraf çek" }).waitFor();
  const chooser3 = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Fotoğraf çek" }).click();
  await (await chooser3).setFiles([join(IMAGES, "sayfa1.jpg")]);
  await page.getByText("Tümü gönderildi").waitFor({ timeout: 60_000 });
  await shot("11-telefon-tarama");
  ok("Telefon görünümü: alt menü, tarama akışı, kuyruktan gönderim");

  // 12) Çevrim dışı tarama: bağlantı yokken çek, bağlantı gelince gönder
  await context.setOffline(true);
  const chooser4 = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Sonraki sayfayı çek" }).click();
  await (await chooser4).setFiles([join(IMAGES, "sayfa2.jpg")]);
  await page.getByText(/bağlantı bekliyor/).waitFor({ timeout: 10_000 });
  await shot("12-cevrimdisi");
  await context.setOffline(false);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await page.getByText("Tümü gönderildi").waitFor({ timeout: 60_000 });
  ok("Çevrim dışı çekim kuyrukta bekledi, bağlantı gelince gönderildi");

  if (errors.length) throw new Error("Tarayıcı hataları:\n" + errors.join("\n"));
  console.log(`\nTÜM ADIMLAR BAŞARILI (${steps.length})`);
} catch (e) {
  await shot("hata").catch(() => {});
  console.error("\nHATA:", e.message);
  if (errors.length) console.error("Tarayıcı hataları:\n" + errors.join("\n"));
  process.exitCode = 1;
} finally {
  await browser.close();
}
