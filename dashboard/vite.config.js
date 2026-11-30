import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { writeFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";

// The client opens the dashboard by double-clicking a file: no internet, no server.
// So the app is built as ONE classic script (IIFE, not an ES module) and inlined with the CSS into
// ../delivery/dashboard.html. Classic inline scripts run from file:// in every browser.
function singleFile() {
  return {
    name: "single-file",
    enforce: "post",
    generateBundle(_, bundle) {
      const html = Object.values(bundle).find((f) => f.fileName === "index.html");
      let out = html.source.replace(/<script[^>]*src="[^"]*"[^>]*><\/script>/g, "").replace(/<link[^>]*rel="stylesheet"[^>]*>/g, "");
      let css = "", js = "";
      for (const f of Object.values(bundle)) {
        if (f.fileName.endsWith(".css")) css += f.source;
        if (f.fileName.endsWith(".js")) js += f.code;
      }
      js = js.replace(/<\/script/gi, "<\\/script");
      out = out.replace("</head>", () => `<style>${css}</style>\n</head>`)
               .replace("</body>", () => `<script>${js}</script>\n</body>`);
      const dest = resolve(__dirname, "../delivery");
      mkdirSync(dest, { recursive: true });
      writeFileSync(resolve(dest, "dashboard.html"), out);
      console.log(`\n  single file -> delivery/dashboard.html (${Math.round(out.length / 1024)} KB)`);
    },
  };
}

export default defineConfig({
  base: "./",
  plugins: [react(), singleFile()],
  build: {
    target: "es2018",
    cssCodeSplit: false,
    modulePreload: false,
    chunkSizeWarningLimit: 2000,
    assetsInlineLimit: 1e7, // keep the logo (or any image) inside the single offline file
    rollupOptions: { output: { format: "iife", inlineDynamicImports: true } },
  },
});
