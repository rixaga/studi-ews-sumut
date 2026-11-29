import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const akar = fileURLToPath(new URL(".", import.meta.url));

export default defineConfig(({ mode }) => ({
  // dev memakai /, build dan preview memakai path proyek GitHub Pages.
  base: mode === "production" ? "/studi-ews-sumut/" : "/",
  server: { host: "0.0.0.0", port: 5173 },
  preview: { host: "0.0.0.0", port: 4173 },
  build: {
    rollupOptions: {
      input: {
        main: resolve(akar, "index.html"),
        v2: resolve(akar, "v2/index.html"),
      },
    },
  },
}));
