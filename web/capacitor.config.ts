import type { CapacitorConfig } from "@capacitor/cli";

// Android uygulaması web paneliyle aynı kodu kullanır (dist klasörü).
// Android projesi depoda mobile/android altında durur.
const config: CapacitorConfig = {
  appId: "com.kitaptarama.app",
  appName: "Kitap Tarama",
  webDir: "dist",
  android: {
    path: "../mobile/android",
  },
  server: {
    androidScheme: "https",
  },
};

export default config;
