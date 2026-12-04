import path from "node:path";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./app"),
      "@shared": path.resolve(__dirname, "./shared"),
    },
  },
  test: {
    environment: "happy-dom",
    include: ["app/**/*.spec.ts", "app/**/*.spec.tsx", "tests/**/*.spec.ts", "tests/**/*.spec.tsx"],
    exclude: ["**/node_modules/**", "**/.git/**", "**/dist/**", "tests/e2e/**"],
  },
});
