import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { findLanguage, jobLanguages, LANGUAGES } from "./languages.js";

const scorer = (file) => readFile(new URL(`../ocaml-scoring/ocaml_scoring/lib/${file}`, import.meta.url), "utf8");

test("the website and the OCaml scorer have the same languages", async () => {
  const names = (await scorer("signal.ml")).match(/(?<=-> ")[^"]+/g);
  assert.deepEqual(names, LANGUAGES);

  // Every word that gives a job its tag must also be found on the website.
  const block = (await scorer("detect.ml")).split("let phrases = function")[1].split("(* These count")[0];
  const groups = block.split("| Signal.").slice(1).map((group) => group.split("->")[1].match(/(?<=")[^";]+(?=")/g));
  assert.equal(groups.length, LANGUAGES.length);
  groups.forEach((words, index) => {
    for (const word of words.filter((word) => !["ocamlpro", "lean", "rust"].includes(word))) {
      assert.ok(findLanguage(`We use ${word}, too`, LANGUAGES[index]), word);
    }
  });
});

test("ordinary words are not languages, and other tags are not shown", () => {
  assert.equal(findLanguage("We trust a lean team", "Lean"), null);
  assert.equal(findLanguage("We trust robust code", "Rust"), null);
  assert.equal(findLanguage("C# and .NET", "F#"), null);
  assert.equal(findLanguage("Proofs in Lean and Rust", "Lean")[0], "Lean");
  assert.deepEqual(jobLanguages({ tags: ["Lean", "Compilers", "OCaml"] }), ["Lean", "OCaml"]);
  assert.deepEqual(jobLanguages({ tags: null }), []);
});
