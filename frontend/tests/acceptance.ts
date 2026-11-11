// Locked helper for acceptance tests: ticket tags + the expected-failure manifest.
//
//   const ticketTest = acceptanceTests(import.meta.url);
//   ticketTest(7, "shows store cards", async () => { ... });
//
// registers a Vitest test titled "[#7] shows store cards" with the id
// "tests/t07-search.test.tsx::[#7] shows store cards". If that id is listed in
// tests/expected-failures.txt the test runs as `it.fails`: it must fail, and the run fails
// if it passes. A ticket agent makes its tests pass and then deletes their lines from the
// manifest; the locked test files are never edited. Run one ticket's tests with
// `npx vitest run -t "\[#7\]"`.

import { readFileSync, existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { it } from "vitest";

const FRONTEND_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const MANIFEST = path.join(FRONTEND_DIR, "tests", "expected-failures.txt");

function readManifest(): Set<string> {
  if (!existsSync(MANIFEST)) return new Set();
  return new Set(
    readFileSync(MANIFEST, "utf8")
      .split("\n")
      .map((line) => line.trim())
      // Full-line comments only: ids themselves contain "#".
      .filter((line) => line && !line.startsWith("#")),
  );
}

const expectedFailures = readManifest();
const registered = new Set<string>();

export function acceptanceTests(fileUrl: string) {
  const file = path
    .relative(FRONTEND_DIR, fileURLToPath(fileUrl))
    .split(path.sep)
    .join("/");

  return function ticketTest(
    ticket: number,
    name: string,
    fn: () => unknown | Promise<unknown>,
    timeout?: number,
  ): void {
    const title = `[#${ticket}] ${name}`;
    const id = `${file}::${title}`;
    if (registered.has(id)) {
      throw new Error(`Duplicate acceptance test id: ${id}`);
    }
    registered.add(id);
    (expectedFailures.has(id) ? it.fails : it)(title, fn, timeout);
  };
}
