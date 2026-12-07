/**
 * Lint rules: typescript-eslint's strictest type-aware set, and the rules of React hooks.
 */

import js from "@eslint/js";
import { defineConfig } from "eslint/config";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default defineConfig(
  { ignores: ["dist"] },
  js.configs.recommended,
  tseslint.configs.strictTypeChecked,
  reactHooks.configs.flat.recommended,
  {
    languageOptions: {
      globals: globals.browser,
      parserOptions: {
        projectService: { allowDefaultProject: ["eslint.config.js"] },
        tsconfigRootDir: import.meta.dirname,
      },
    },
  },
  // This file is plain JavaScript, run by Node: the type-aware rules have no types to check.
  { files: ["eslint.config.js"], extends: [tseslint.configs.disableTypeChecked] },
);
