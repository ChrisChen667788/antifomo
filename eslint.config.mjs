import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    files: ["miniapp/**/*.js", "browser-extension/**/*.js"],
    languageOptions: {
      sourceType: "commonjs",
    },
    rules: {
      "@typescript-eslint/no-require-imports": "off",
    },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    ".next-*/**",
    ".next-screenshots/**",
    "out/**",
    // Local trial and media artifacts are untracked. Source scripts remain linted.
    "output/**",
    "build/**",
    "backend/.venv*/**",
    // Vendored animation runtime; authored marketing scripts remain linted.
    "videos/anti-fomo-promo/assets/gsap.min.js",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
