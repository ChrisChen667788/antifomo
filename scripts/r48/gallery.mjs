// Export only the named screenshots and numeric evidence. Do not copy raw
// browser reports, authentication data, traces, or arbitrary files in a run.
import assert from "node:assert/strict";
import { dirname, join, resolve } from "node:path";
import {
  existsSync,
  copyFileSync,
  mkdirSync,
  readFileSync,
  writeFileSync,
} from "node:fs";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL(".", import.meta.url));
assert.equal(process.argv.length, 5, "gallery.mjs R44_DIR R48_DIR OUTPUT");
const [old, current, out] = process.argv.slice(2).map((v) => resolve(v));
const base = join(here, "../r44");

function load(root, version) {
  const read = (path) => JSON.parse(readFileSync(join(root, path), "utf8"));
  const reading = read("reading/checks.json");
  assert.equal(reading.version, version, "Check reading release in " + root);
  const forms = read("form.json");
  assert.equal(forms.version, version, "Check form release in " + root);
  return {
    root,
    version,
    reading: reading.runs,
    forms: forms.runs,
    view: read("viewport/checks.json"),
  };
}
const builds = [load(old, "R44"), load(current, "R48")];
const measurements = {};
const shots = new Map();
function capture(build, path, width, height) {
  const file = join(build.root, path);
  const name = build.version + "-" + path.split("/").at(-1);
  const png = readFileSync(file);
  assert.equal(png.subarray(0, 8).toString("hex"), "89504e470d0a1a0a", file);
  assert.deepEqual(
    [png.readUInt32BE(16), png.readUInt32BE(20)],
    [width, height],
    file,
  );
  assert.ok(!shots.has(name), "Duplicate screen " + name);
  shots.set(name, file);
}
function one(rows, when, description) {
  const matches = rows.filter(when);
  assert.equal(matches.length, 1, description);
  const [row] = matches;
  assert.ok(row.ok && row.writes === 0, description);
  return row;
}
function px(n) {
  assert.ok(Number.isSafeInteger(n) && n > 0, "Missing height");
  return n;
}
for (const build of builds) {
  for (const engine of ["chromium", "webkit"]) {
    for (const lang of ["zh", "en"]) {
      const prefix = engine + "-" + lang;
      const match = (row) =>
        row.engine === engine && row.en === (lang === "en");
      for (const width of [320, 390, 1440]) {
        const key = [engine, width, lang].join("-");
        const id = build.version + "-" + key;
        const height = width === 1440 ? 960 : 844;
        const row = one(
          build.reading,
          (r) => match(r) && r.width === width,
          id,
        );
        const f = row.full;
        assert.equal(f.mode, "all");
        assert.deepEqual(
          [f.people, f.roles, f.actions, f.checks, f.sourceCount],
          [6, 6, 3, 3, 6],
          id,
        );
        const { summary, decision, contacts, value, forecast } = f.heights;
        measurements[id] = {
          total: px(f.height),
          start: px(summary),
          network: px(decision),
          roles: px(contacts),
          review: px(value) + px(forecast),
        };
        for (const stage of ["network", "roles", "start", "review", "risk"]) {
          const path = "reading/" + key + "-" + stage + ".png";
          assert.ok(row.shots.includes(path), path);
          capture(build, path, width, height);
        }
        if (width === 320) continue;
        const form = one(
          build.forms,
          (r) => r.engine === engine && r.width === width && r.lang === lang,
          id + " form",
        );
        for (const stage of ["payment", "correction", "currency"]) {
          const path = "form-" + key + "-" + stage + ".png";
          assert.ok(form.shots.includes(path), path);
          capture(build, path, width, height);
        }
      }
      const view = one(
        build.view,
        match,
        build.version + " " + prefix + " viewport",
      );
      for (const [w, h] of [
        [390, 352],
        [844, 390],
        [320, 640],
      ]) {
        assert.ok(
          view.states.some(
            (s) => s.width === w && s.height === h && s.focused && s.inView,
          ),
        );
        capture(build, "viewport/" + prefix + "-" + w + ".png", w, h);
      }
      assert.ok(view.scaled.font > 16);
      capture(build, "viewport/" + prefix + "-large.png", 320, 640);
    }
  }
}
assert.equal(shots.size, 200);
// Desktop modes were introduced in R46. If present, show them together
// within the current build only, outside the 100 old/new comparisons.
const layouts = {};
if (existsSync(join(current, "layout"))) {
  const report = JSON.parse(
    readFileSync(join(current, "layout/checks.json"), "utf8"),
  );
  for (const engine of ["chromium", "webkit"]) {
    for (const lang of ["zh", "en"]) {
      const prefix = engine + "-" + lang;
      const run = one(
        report.runs,
        (r) => r.engine === engine && r.en === (lang === "en"),
        prefix + " layout",
      );
      assert.ok(run.filterRetained && run.focusReturned);
      layouts[prefix] = {};
      for (const [mode, label] of [
        ["standard", "initial"],
        ["reading", "focus"],
        ["wide", "compare"],
        ["narrow", "narrow"],
      ]) {
        const path = "layout/" + prefix + "-" + mode + ".png";
        const state = run.states.find((s) => s.label === label);
        assert.ok(run.shots.includes(path), path);
        const phone = mode === "narrow";
        assert.equal(state.viewport, phone ? 320 : 1920);
        layouts[prefix][mode] = px(state.main);
        capture(builds[1], path, state.viewport, phone ? 844 : 1000);
      }
    }
  }
  assert.equal(shots.size, 216);
}
mkdirSync(dirname(out), { recursive: true });
mkdirSync(out); // Require a fresh output directory after the evidence passes.
mkdirSync(join(out, "screens"));
for (const [name, file] of shots)
  copyFileSync(file, join(out, "screens", name));
mkdirSync(join(out, "field"));
for (const f of ["index.html", "field.css", "field.js"])
  copyFileSync(join(here, "field", f), join(out, "field", f));
mkdirSync(join(out, "study"));
for (const f of ["index.html", "main.js", "style.css", "README.md"])
  copyFileSync(join(base, "study", f), join(out, "study", f));
copyFileSync(join(here, "../../src/app/icon.svg"), join(out, "mark.svg"));
copyFileSync(join(here, "viewer.js"), join(out, "viewer.js"));
const template = readFileSync(join(here, "gallery.html"), "utf8");
writeFileSync(
  join(out, "index.html"),
  template.replace("MEASUREMENTS", JSON.stringify({ measurements, layouts })),
);
writeFileSync(
  join(out, "gallery.css"),
  [base, here]
    .map((folder) => readFileSync(join(folder, "gallery.css"), "utf8"))
    .join("\n"),
);
console.log("R44 → R48", shots.size, "original screenshots in", out);
