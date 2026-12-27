import { readFileSync } from "node:fs";
import { strict as assert } from "node:assert";

const read = (file) => readFileSync(new URL("../" + file, import.meta.url), "utf8");
const { version } = JSON.parse(read("package.json"));
const lock = JSON.parse(read("package-lock.json"));
const part = "(0|[1-9][0-9]*)";
const pattern = new RegExp("^" + part + "\\." + part + "\\." + part + "(?:-(?:alpha|beta|rc)\\.[1-9][0-9]*)?$");

assert.match(version, pattern, "Expected X.Y.Z or X.Y.Z-rc.N in package.json");
assert.equal(lock.version, version, "package-lock.json version");
assert.equal(lock.packages[""].version, version, "npm root package version");
const backend = read("backend/app/__init__.py").match(/^__version__ = "([^"]+)"$/m);
assert.equal(backend?.[1], version, "FastAPI package version");
for (const file of ["README.md", "README.zh-CN.md", "README.en.md", "CHANGELOG.md", "docs/current-product-status.md"]) {
  const heading = read(file).split("\n").slice(0, 6).join("\n");
  assert.ok(heading.includes(version), file + " must identify " + version + " near the top");
}
if (process.env.GITHUB_REF_TYPE === "tag") {
  assert.equal(process.env.GITHUB_REF_NAME, "v" + version, "Release tag must match the product");
}
console.log("Anti-FOMO " + version + " · npm, FastAPI and public documentation agree.");
