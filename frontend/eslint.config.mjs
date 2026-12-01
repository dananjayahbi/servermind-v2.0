import nextVitals from "eslint-config-next/core-web-vitals";

const config = [
  {
    ignores: [".next/**", "out/**", "node_modules/**", "next-env.d.ts", "*.tsbuildinfo"],
  },
  ...nextVitals,
  {
    rules: {
      "react-hooks/exhaustive-deps": "warn",
      // The console hydrates several forms from server queries. This is a
      // deliberate external-store sync, not derived state.
      "react-hooks/set-state-in-effect": "off",
      "@next/next/no-img-element": "off",
    },
  },
];

export default config;
