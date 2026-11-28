import { readdirSync } from "node:fs"

import js from "@eslint/js"
import { defineConfig, globalIgnores } from "eslint/config"
import { createTypeScriptImportResolver } from "eslint-import-resolver-typescript"
import checkFile from "eslint-plugin-check-file"
import { importX } from "eslint-plugin-import-x"
import reactHooks from "eslint-plugin-react-hooks"
import reactRefresh from "eslint-plugin-react-refresh"
import globals from "globals"
import tseslint from "typescript-eslint"

export const SHADCN_GENERATED = [
  "src/components/ui/**",
  "src/components/theme-provider.tsx",
  "src/hooks/use-mobile.ts",
  "src/lib/utils.ts",
]

const features = (() => {
  try {
    return readdirSync("./src/features", { withFileTypes: true })
      .filter((d) => d.isDirectory())
      .map((d) => d.name)
  } catch {
    return []
  }
})()

const SHARED = [
  "./src/components",
  "./src/hooks",
  "./src/lib",
  "./src/types",
  "./src/utils",
  "./src/config",
  "./src/stores",
]

export const restrictedPathZones = [
  ...features.map((name) => ({
    target: `./src/features/${name}`,
    from: "./src/features",
    except: [`./${name}`],
  })),
  { target: "./src/features", from: "./src/app" },
  { target: SHARED, from: ["./src/features", "./src/app"] },
  {
    target: ["./src/app", "./src/features", ...SHARED],
    from: "./src/testing",
    except: [],
  },
]

const BANNED_JSX = [
  "button",
  "input",
  "select",
  "option",
  "textarea",
  "dialog",
  "label",
  "progress",
  "meter",
  "details",
  "summary",
  "table",
  "form",
  "a",
]

export default defineConfig([
  globalIgnores(["dist", "coverage", ...SHADCN_GENERATED]),
  {
    files: ["**/*.{ts,tsx}"],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
      importX.flatConfigs.recommended,
      importX.flatConfigs.typescript,
    ],
    languageOptions: { globals: globals.browser },
    settings: {
      "import-x/resolver-next": [createTypeScriptImportResolver({ project: "./tsconfig.app.json" })],
    },
    plugins: { "check-file": checkFile },
    rules: {
      "react-refresh/only-export-components": "off",
      "import-x/no-restricted-paths": ["error", { zones: restrictedPathZones }],
      "import-x/no-cycle": "error",
      "import-x/no-named-as-default": "off",
      "import-x/no-named-as-default-member": "off",
      "import-x/order": [
        "error",
        {
          groups: ["builtin", "external", "internal", "parent", "sibling", "index", "object"],
          pathGroups: [{ pattern: "@/**", group: "internal" }],
          "newlines-between": "always",
          alphabetize: { order: "asc", caseInsensitive: true },
        },
      ],
      "linebreak-style": ["error", "unix"],
      "@typescript-eslint/no-unused-vars": ["error"],
      "check-file/filename-naming-convention": [
        "error",
        { "**/*.{ts,tsx}": "KEBAB_CASE" },
        { ignoreMiddleExtensions: true },
      ],
    },
  },
  {
    files: ["**/__tests__/**", "**/*.test.{ts,tsx}", "src/testing/**"],
    rules: {
      "import-x/no-restricted-paths": ["error", { zones: restrictedPathZones.filter((z) => z.from !== "./src/testing") }],
    },
  },
  {
    files: ["src/**/!(__tests__)/*"],
    plugins: { "check-file": checkFile },
    rules: {
      "check-file/folder-naming-convention": ["error", { "**/*": "KEBAB_CASE" }],
    },
  },
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["**/__tests__/**", "**/*.test.{ts,tsx}"],
    rules: {
      "no-restricted-syntax": [
        "error",
        ...BANNED_JSX.map((tag) => ({
          selector: `JSXOpeningElement[name.name='${tag}']`,
          message: `<${tag}> is hand-rolled UI: use the shadcn component from @/components/ui.`,
        })),
        {
          selector: "JSXOpeningElement[name.name=/^[a-z]/] > JSXAttribute[name.name='role']",
          message: "An ARIA widget must be a shadcn component, not role= on a raw element.",
        },
        {
          selector: "NewExpression[callee.name=/^(EventSource|XMLHttpRequest|WebSocket)$/]",
          message: "Network access lives in src/lib only.",
        },
        {
          selector: "CallExpression[callee.name='fetch']",
          message: "Use the api client in src/lib/api-client.ts.",
        },
      ],
      "no-restricted-imports": [
        "error",
        {
          paths: [{ name: "radix-ui", message: "Use the shadcn component from @/components/ui." }],
          patterns: [
            { group: ["@radix-ui/*"], message: "Use the shadcn component from @/components/ui." },
            {
              group: ["@mui/*", "antd", "antd/*", "@chakra-ui/*", "@headlessui/*", "@ui-sdk/*", "@mantine/*", "react-bootstrap", "@ark-ui/*", "@base-ui-components/*", "@nextui-org/*", "@heroui/*"],
              message: "Only shadcn components are allowed.",
            },
          ],
        },
      ],
    },
  },
  {
    files: ["src/lib/**/*.ts"],
    rules: { "no-restricted-syntax": "off" },
  },
])
