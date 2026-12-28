
type input = {
  title : string;
  score : float;
  description : string option;
  source : string option;
}

type decision = {
  accepted : bool;
  reason : string;
  title_signals : string list;
}

let threshold = 30.0

(* "Lean" is left out: in a title it is usually the management method. *)
let strong_title_signals =
  Signal.
    [
      ("OCaml", Detect.phrases Ocaml);
      ("OxCaml", Detect.phrases OxCaml);
      ("Compiler", Detect.phrases Compiler);
      ("Compilation", [ "compilation" ]);
      ("Dune", Detect.phrases Dune);
      ("opam", Detect.phrases Opam);
      ("Functional programming", Detect.phrases Functional_programming);
      ("Programming languages", Detect.phrases Programming_languages);
      ("Type systems", Detect.phrases Type_systems);
      ("Static analysis", Detect.phrases Static_analysis);
      ("Formal verification", Detect.phrases Formal_verification);
      ("Formal methods", Detect.phrases Formal_methods);
      ("OCaml ecosystem", Detect.phrases Ocaml_ecosystem);
      ("Rocq / Coq", Detect.phrases Rocq);
      ("Isabelle", Detect.phrases Isabelle);
      ("Agda", Detect.phrases Agda);
      ("Proof assistants", Detect.phrases Proof_assistants);
      ("Theorem proving", Detect.phrases Theorem_proving);
      ("Abstract interpretation", Detect.phrases Abstract_interpretation);
      ("Program analysis", Detect.phrases Program_analysis);
      ("Program verification", Detect.phrases Program_verification);
    ]

let title_signals title =
  let title = Option.value title ~default:"" in
  List.filter_map
    (fun (name, phrases) ->
      if List.exists (Detect.contains title) phrases then Some name else None)
    strong_title_signals

let has_description = function
  | Some description -> String.trim description <> ""
  | None -> false

let is_non_opportunity_title title =
  let title = String.lowercase_ascii (String.trim title) in
  let starts_with prefix =
    String.length title >= String.length prefix
    && String.sub title 0 (String.length prefix) = prefix
  in
  starts_with "[ann]"
  || starts_with "awesome "
  || title = "spontaneous application"
  || starts_with "available for hire"

let decide job =
  let signals = title_signals (Some job.title) in
  let source =
    job.source
    |> Option.value ~default:""
    |> String.trim
    |> String.lowercase_ascii
  in
  let description_present = has_description job.description in
  let accept reason =
    { accepted = true; reason; title_signals = signals }
  in
  let reject reason =
    { accepted = false; reason; title_signals = signals }
  in
  if is_non_opportunity_title job.title then
    reject "title identifies an announcement or aggregate job list"
  else if source = "jane street" || source = "ocaml discuss jobs" then
    if description_present then
      accept (source ^ " listing has a description for LLM review")
    else
      reject (source ^ " listing has no description")
  else if source = "ocaml.org jobs" then
    accept "OCaml.org Jobs listing eligible for LLM review"
  else if source = "suggested" then
    accept "suggestion approved by the site owner"
  else if source = "types/announce" && job.score > 0.0 && description_present
  then accept "programming-language research post for LLM review"
  else if signals <> [] then
    accept
      ("explicit OCaml-relevant title signal: " ^ String.concat ", " signals)
  else if job.score >= threshold && description_present then
    accept
      (Printf.sprintf
         "score %g meets the %.0f-point threshold with a source description"
         job.score threshold)
  else if job.score >= threshold then
    reject
      (Printf.sprintf
         "score %g has no description or explicit OCaml-relevant title signal"
         job.score)
  else if job.score > 0.0 then
    reject
      (Printf.sprintf
         "score %g is below the %.0f-point threshold without an explicit title signal"
         job.score threshold)
  else
    reject "no deterministic OCaml-relevance evidence"
