import hooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "src/model/api.gen.ts", "src/scene/city-art.mjs"] },
  ...tseslint.configs.strict,
  {
    plugins: { "react-hooks": hooks },
    rules: {
      "react-hooks/rules-of-hooks": "error",
      "react-hooks/exhaustive-deps": "error",
      "@typescript-eslint/no-non-null-assertion": "off",
      "no-restricted-properties": ["error", { property: "dangerouslySetInnerHTML", message: "Render untrusted content as text." }],
    },
  },
);
