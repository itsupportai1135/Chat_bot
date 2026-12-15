import fs from "node:fs";
import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const certPath = path.resolve(__dirname, ".certs/dev-cert.pem");
const keyPath = path.resolve(__dirname, ".certs/dev-key.pem");
const useHttps =
  (process.env.VITE_HTTPS === "true" || process.argv.includes("5174")) &&
  fs.existsSync(certPath) &&
  fs.existsSync(keyPath);

const httpsConfig = useHttps
  ? {
      key: fs.readFileSync(keyPath),
      cert: fs.readFileSync(certPath)
    }
  : undefined;

const apiProxy = {
  "/api": {
    target: "http://127.0.0.1:8000",
    changeOrigin: true
  },
  "/auth": {
    target: "http://127.0.0.1:8000",
    changeOrigin: true
  }
};

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    https: httpsConfig,
    proxy: apiProxy
  },
  preview: {
    host: true,
    port: 4173,
    https: httpsConfig,
    proxy: apiProxy
  }
});
