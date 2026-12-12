// Baut `lib/drei.js` aus den fest versionierten Paketen (läuft beim Bau des Modal-Abbilds, nie auf dem Mac).
import { build } from "esbuild";

await build({
  entryPoints: [new URL("drei_eingang.js", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  minify: true,
  target: "es2022",
  outfile: new URL("lib/drei.js", import.meta.url).pathname,
  logLevel: "info",
});
