// All images are original captures. Only allow the named evidence groups out.
import assert from "node:assert/strict";
import { join, resolve } from "node:path";
import {
  copyFileSync,
  readFileSync,
  writeFileSync,
  mkdirSync,
  existsSync,
} from "node:fs";
import { fileURLToPath } from "node:url";
const here = fileURLToPath(new URL(".", import.meta.url));
assert.equal(process.argv.length, 5, "gallery.mjs R40_DIR R44_DIR OUTPUT");
const [old, current, out] = process.argv.slice(2).map((v) => resolve(v));
const save = (dir, src, dest) => {
  const key = join(out, dest);
  mkdirSync(resolve(key, ".."), { recursive: true });
  copyFileSync(join(dir, src), key);
};
assert.ok(!existsSync(out), "Use a fresh directory");
const rows = [];
for (const engine of ["chromium", "webkit"]) {
  for (const width of [390, 320, 1440]) {
    for (const lang of ["zh", "en"]) {
      const key = [engine, width, lang].join("-");
      for (const [v, dir] of [
        ["R40", old],
        ["R44", current],
      ]) {
        const r = JSON.parse(
          readFileSync(join(dir, "reading/checks.json"), "utf8"),
        );
        const m = r.runs.find(
          (x) =>
            x.engine === engine &&
            x.width === width &&
            x.en === (lang === "en"),
        );
        assert.ok(
          r.version === v &&
            m?.ok &&
            m.full.mode === "all" &&
            m.full.people === 6 &&
            m.full.roles === 6,
        );
        rows.push({ key, v, px: m.full.height });
        for (const stage of ["start", "roles", "network", "review", "risk"]) {
          save(
            dir,
            "reading/" + key + "-" + stage + ".png",
            "screens/" + v + "-" + key + "-" + stage + ".png",
          );
        }
        if (width !== 320)
          for (const stage of ["payment", "correction", "currency"]) {
            save(
              dir,
              "form-" + key + "-" + stage + ".png",
              "screens/" + v + "-" + key + "-" + stage + ".png",
            );
          }
      }
    }
  }
  for (const lang of ["zh", "en"]) {
    for (const state of ["320", "390", "844", "large"]) {
      const name = engine + "-" + lang + "-" + state + ".png";
      save(current, "viewport/" + name, "screens/" + name);
    }
  }
}
save(here, "../../src/app/icon.svg", "mark.svg");
for (const f of ["index.html", "main.js", "style.css", "README.md"])
  save(here, "study/" + f, "study/" + f);
for (const f of ["gallery.css", "viewer.js"]) save(here, f, f);
const template = readFileSync(join(here, "gallery.html"), "utf8");
writeFileSync(
  join(out, "index.html"),
  template.replace("MEASUREMENTS", JSON.stringify(rows)),
);
