/// <reference types="vitest/config" />
import path from "node:path";
import { defineConfig, type Plugin, type PluginOption } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Backend that dev mode proxies to (FastAPI). Override with KT_BACKEND=http://127.0.0.1:8010.
const backend = process.env.KT_BACKEND || "http://127.0.0.1:8000";

// sonner writes its CSS into a <style> tag when it loads, which the Content-Security-Policy blocks.
// main.tsx imports the same CSS as a file instead. The build fails if sonner changes shape.
function sonnerStaticCss(): Plugin {
  return {
    name: "kt-sonner-static-css",
    apply: "build",
    enforce: "pre",
    transform(code, id) {
      if (!/node_modules[\/]sonner[\/]dist[\/]index\.mjs/.test(id)) return null;
      const marker = "function __insertCSS(code) {";
      if (!code.includes(marker)) this.error("sonner changed: update kt-sonner-static-css");
      return { code: code.replace(marker, `${marker}
  return;`), map: null };
    },
  };
}

export default defineConfig(async ({ mode }) => {
  const plugins: PluginOption[] = [sonnerStaticCss(), react(), tailwindcss()];
  // `npm run dev:stub` only: an in-memory /api/* stub for UI work before the auth backend
  // merges. It lives in frontend/dev/ and runs inside the Vite dev server, so it can never
  // end up in dist. Plain `npm run dev` proxies /api to the real backend.
  if (mode === "stub") {
    const { authStub } = await import("./dev/auth-stub");
    plugins.push(authStub());
  }
  const proxied = ["/api", "/health", "/topics", "/search", "/doubt", "/static"];
  return {
    plugins,
    resolve: { alias: { "@": path.resolve(__dirname, "src") } },
    server: {
      port: Number(process.env.KT_DEV_PORT || 5173),
      strictPort: true,
      proxy: {
        ...Object.fromEntries(proxied.map((p) => [p, { target: backend, changeOrigin: false }])),
        "/ws": { target: backend.replace(/^http/, "ws"), ws: true },
      },
    },
    build: { outDir: "dist", emptyOutDir: true, sourcemap: false, chunkSizeWarningLimit: 700 },
    test: {
      environment: "jsdom",
      include: ["tests/**/*.test.ts", "tests/**/*.test.tsx"],
    },
  };
});
