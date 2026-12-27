(* The phrases that show each signal. A phrase matches whole words only. *)
let phrases = function
  (* OCamlPro's short listings often leave out the language they use. *)
  | Signal.Ocaml -> [ "ocaml"; "ocamlpro" ]
  | Signal.OxCaml -> [ "oxcaml" ]
  | Signal.Compiler -> [ "compiler"; "compilateur" ]
  | Signal.Dune -> [ "dune" ]
  | Signal.Opam -> [ "opam" ]
  | Signal.Functional_programming -> [ "functional programming" ]
  (* "Langage de programmation" is left out: in French listings it is nearly
     always a Python or MATLAB requirement. *)
  | Signal.Programming_languages -> [ "programming language" ]
  | Signal.Type_systems -> [ "type system" ]
  | Signal.Static_analysis ->
      [ "static analysis"; "analyse statique"; "analyses statiques" ]
  | Signal.Formal_verification ->
      [ "formal verification"; "vérification formelle" ]
  | Signal.Formal_methods ->
      [ "formal methods"; "méthode formelle"; "méthodes formelles" ]
  | Signal.Ocaml_ecosystem -> [ "ocaml ecosystem" ]
  | Signal.Rocq -> [ "rocq"; "coq" ]
  | Signal.Lean -> [ "lean" ]
  | Signal.Isabelle -> [ "isabelle" ]
  | Signal.Agda -> [ "agda" ]
  | Signal.Proof_assistants ->
      [
        "proof assistant";
        "assistant de preuve";
        "assistants de preuve";
        "assistant à la preuve";
        "assistants à la preuve";
      ]
  | Signal.Theorem_proving -> [ "theorem proving"; "theorem prover" ]
  | Signal.Abstract_interpretation -> [ "abstract interpretation" ]
  | Signal.Program_analysis -> [ "program analysis" ]
  | Signal.Program_verification -> [ "program verification" ]

let all_signals =
  Signal.
    [
      Ocaml;
      OxCaml;
      Compiler;
      Dune;
      Opam;
      Functional_programming;
      Programming_languages;
      Type_systems;
      Static_analysis;
      Formal_verification;
      Formal_methods;
      Ocaml_ecosystem;
      Rocq;
      Lean;
      Isabelle;
      Agda;
      Proof_assistants;
      Theorem_proving;
      Abstract_interpretation;
      Program_analysis;
      Program_verification;
    ]

(* Bytes from 128 up belong to accented letters in UTF-8. *)
let is_word_char = function
  | 'a' .. 'z' | 'A' .. 'Z' | '0' .. '9' | '_' | '\128' .. '\255' -> true
  | _ -> false

(* Whether [text] has [phrase] as whole words, with an optional plural "s". *)
let contains text phrase =
  let text = String.lowercase_ascii text in
  let length = String.length text in
  let pattern = Str.regexp_string (String.lowercase_ascii phrase) in
  let is_end index = index >= length || not (is_word_char text.[index]) in
  let rec search from =
    match Str.search_forward pattern text from with
    | exception Not_found -> false
    | start ->
        let stop = Str.match_end () in
        ((start = 0 || not (is_word_char text.[start - 1]))
        && (is_end stop || (text.[stop] = 's' && is_end (stop + 1))))
        || search (start + 1)
  in
  search 0

let has_signal text signal = List.exists (contains text) (phrases signal)

let detect job =
  let text =
    String.concat " "
      [
        job.Job.title;
        Option.value job.Job.company ~default:"";
        Option.value job.Job.description ~default:"";
      ]
  in
  List.rev (List.filter (has_signal text) all_signals)
