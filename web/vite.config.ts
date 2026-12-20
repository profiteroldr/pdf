import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

// Geliştirme sırasında API isteklerini yerel sunucuya yönlendirir.
const API = process.env.API_URL || "http://localhost:8000";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      // Mobil uygulamada (Capacitor) service worker gerekmez; yalnızca web'de çalışır.
      injectRegister: null,
      manifest: {
        name: "Kitap Tarama",
        short_name: "Tarama",
        description: "Kitap ve belge tarama",
        lang: "tr",
        start_url: "/",
        display: "standalone",
        background_color: "#F8FAFC",
        theme_color: "#2563EB",
        icons: [
          { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        navigateFallback: "/index.html",
        navigateFallbackDenylist: [/^\/api\//],
        globPatterns: ["**/*.{js,css,html,png,svg,woff2}"],
      },
    }),
  ],
  server: { proxy: { "/api": API } },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 900 },
});
