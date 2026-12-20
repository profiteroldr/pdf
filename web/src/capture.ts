// Fotoğraf çekme: mobil uygulamada telefonun kamerası, web'de tarayıcının
// dosya/kamera seçicisi kullanılır.

import { Camera, CameraResultType, CameraSource } from "@capacitor/camera";
import { isNative } from "./api";

export interface Shot {
  blob: Blob;
  name: string;
}

function pickFiles(capture: boolean, multiple: boolean): Promise<Shot[]> {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/*,.heic,.heif";
    input.multiple = multiple;
    if (capture) input.setAttribute("capture", "environment");
    input.style.display = "none";
    document.body.appendChild(input);
    let done = false;
    const finish = (files: Shot[]) => {
      if (done) return;
      done = true;
      input.remove();
      resolve(files);
    };
    input.addEventListener("change", () => {
      finish([...(input.files ?? [])].map((f) => ({ blob: f, name: f.name || "sayfa.jpg" })));
    });
    input.addEventListener("cancel", () => finish([]));
    input.click();
  });
}

/** Kamerayla tek fotoğraf çeker. İptal edilirse null döner. */
export async function takePhoto(): Promise<Shot | null> {
  if (!isNative) {
    const files = await pickFiles(true, false);
    return files[0] ?? null;
  }
  try {
    const photo = await Camera.getPhoto({
      source: CameraSource.Camera,
      resultType: CameraResultType.Uri,
      quality: 90,
      correctOrientation: true,
      saveToGallery: false,
    });
    if (!photo.webPath) return null;
    const blob = await (await fetch(photo.webPath)).blob();
    return { blob, name: `sayfa.${photo.format || "jpg"}` };
  } catch {
    return null; // kullanıcı iptal etti
  }
}

/** Galeriden / bilgisayardan birden fazla görsel seçer. */
export async function pickImages(): Promise<Shot[]> {
  if (!isNative) return pickFiles(false, true);
  try {
    const res = await Camera.pickImages({ quality: 90 });
    const shots: Shot[] = [];
    for (const p of res.photos) {
      const blob = await (await fetch(p.webPath)).blob();
      shots.push({ blob, name: `sayfa.${p.format || "jpg"}` });
    }
    return shots;
  } catch {
    return [];
  }
}
