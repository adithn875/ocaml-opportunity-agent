// The languages of the site, in the order of the Language filter. The names are the
// tags that the OCaml scorer gives (ocaml-scoring/ocaml_scoring/lib/signal.ml), and
// languages.test.mjs checks that both lists agree. Each pattern finds the language in
// a text that the scorer has already tagged with it.
const PATTERNS = {
  OCaml: /\b(?:ocaml|oxcaml|hardcaml)\b/i,
  Haskell: /\bhaskell\b/i,
  Rust: /\bRust\b/,
  Scala: /\bscala\b/i,
  "Elixir/Erlang": /\b(?:elixir|erlang)\b/i,
  "F#": /\bf(?:#|-?sharp\b)/i,
  Lean: /\b(?:Lean|lean ?4)\b/,
  Rocq: /\b(?:rocq|coq)\b/i,
  "Other functional": /\b(?:agda|idris|purescript|clojure(?:script)?|functional programm(?:ing|er)|functional language)\b/i,
};

export const LANGUAGES = Object.keys(PATTERNS);

/** Where a text first names the language: a match, or null. */
export function findLanguage(text, language) {
  return PATTERNS[language].exec(text || "");
}

/** The languages of a job, the most important first. Other tags are not shown. */
export function jobLanguages(job) {
  return (job.tags || []).filter((tag) => LANGUAGES.includes(tag));
}
