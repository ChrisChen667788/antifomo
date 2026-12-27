// Node 22 with --experimental-strip-types. Only aggregate counters leave the local file.
import fs from "node:fs";
import { parseFile, compare } from "../src/components/commercial/r18-fts-data.ts";
const path = process.argv[2];
if (!path || fs.statSync(path).size > 524288) throw new Error("Expected one CLI snapshot up to 512 KiB");
const file = parseFile(fs.readFileSync(path, "utf8"));
const rows = compare(file.rows, Date.parse(file.collected));
const counts = by => Object.fromEntries(Object.entries(Object.groupBy(rows, by)).map(([k,v]) => [k,v.length]));
console.log(JSON.stringify({
  source: "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages",
  collected: file.collected, sha256: file.fingerprint,
  notices: new Set(file.rows.map(r => r.notice)).size, lots: rows.length,
  bin: counts(e=>e.bin), status: counts(e=>e.status),
}, null, 2));
