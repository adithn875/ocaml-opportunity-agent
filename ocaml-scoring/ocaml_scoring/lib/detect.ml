(* The words that show each language. A word matches only as a whole. *)
let phrases = function
  (* OCamlPro's short listings often leave out the language they use. *)
  | Signal.Ocaml -> [ "ocaml"; "oxcaml"; "hardcaml"; "ocamlpro" ]
  | Signal.Haskell -> [ "haskell" ]
  | Signal.Rust -> [ "rust" ]
  | Signal.Scala -> [ "scala" ]
  | Signal.Elixir -> [ "elixir"; "erlang" ]
  | Signal.Fsharp -> [ "f#"; "f-sharp"; "fsharp" ]
  | Signal.Lean -> [ "lean"; "lean4" ]
  | Signal.Rocq -> [ "rocq"; "coq" ]
  | Signal.Other_functional ->
      [ "agda"; "idris"; "purescript"; "clojure"; "clojurescript" ]

(* These count as "Other functional" when a listing names no language at all. *)
let general_phrases =
  [
    "functional programming"; "functional programmer"; "functional language";
    "programmation fonctionnelle";
  ]

(* How clearly a listing says that the work uses a language. *)
type strength = Mentioned | Main | Title

let rank = function Mentioned -> 0 | Main -> 1 | Title -> 2

(* Bytes from 128 up belong to accented letters in UTF-8. *)
let is_word_char = function
  | 'a' .. 'z' | 'A' .. 'Z' | '0' .. '9' | '_' | '\128' .. '\255' -> true
  | _ -> false

(* Where [text] has [phrase] as whole words, with an optional plural "s". *)
let positions text phrase =
  let text = String.lowercase_ascii text in
  let length = String.length text in
  let pattern = Str.regexp_string (String.lowercase_ascii phrase) in
  let is_end index = index >= length || not (is_word_char text.[index]) in
  let rec search from found =
    match Str.search_forward pattern text from with
    | exception Not_found -> List.rev found
    | start ->
        let stop = Str.match_end () in
        let whole =
          (start = 0 || not (is_word_char text.[start - 1]))
          && (is_end stop || (text.[stop] = 's' && is_end (stop + 1)))
        in
        search (start + 1) (if whole then (start, stop) :: found else found)
  in
  search 0 []

let contains text phrase = positions text phrase <> []
let contains_any text = List.exists (contains text)

(* "Lean" is a proof assistant only in a listing that is about proofs. *)
let proof_words =
  [
    "lean 4"; "lean4"; "mathlib"; "theorem"; "prover"; "proof assistant";
    "proof engineer"; "formal proof"; "formal verification"; "formal methods";
    "formally verified"; "rocq"; "coq"; "isabelle"; "agda"; "dependent type";
    "lean together"; "lean community";
  ]

(* Phrases around a word that show it means something else. *)
let not_after = function
  | Signal.Haskell ->
      [ "company"; "county"; "street"; "avenue"; "indian"; ", tx"; ", texas"; ", ok"; ", oklahoma" ]
  | Signal.Rust -> [ "belt"; "removal"; "prevention"; "inhibitor"; "-proof"; "-resistant"; "consulting" ]
  | Signal.Elixir -> [ "c formula"; "b formula"; "distribution" ]
  | Signal.Lean ->
      [
        "management"; "manufacturing"; "production"; "six sigma"; "startup";
        "team"; "methodology"; "methodologies"; "principles"; "practices";
        "process"; "processes"; "product"; "operations"; "construction";
        "agile"; "and agile"; "thinking"; "into"; "in"; "on"; "toward"; "towards";
        "engineering team"; "organisation"; "organization"; "company"; "body";
      ]
  | _ -> []

let not_before = function
  | Signal.Haskell -> [ "eddie"; "mr"; "mrs"; "ms"; "dr"; "prof"; "professor" ]
  | Signal.Scala -> [ "la"; "alla" ]
  | Signal.Rust -> [ "anti-"; "of" ]
  | _ -> []

let starts_with_word text phrase =
  let length = String.length phrase in
  String.length text >= length
  && String.sub text 0 length = phrase
  && (String.length text = length || not (is_word_char text.[length]))

let ends_with_word text phrase =
  let length = String.length phrase and size = String.length text in
  size >= length
  && String.sub text (size - length) length = phrase
  && (size = length || not (is_word_char text.[size - length - 1]))

(* Whether the word at [start, stop) really names the language. *)
let is_language ~about_proofs language text (start, stop) =
  let word = String.sub text start (stop - start) in
  let before = String.lowercase_ascii (String.trim (String.sub text 0 start)) in
  let after =
    String.lowercase_ascii
      (String.trim (String.sub text stop (String.length text - stop)))
  in
  (not (List.exists (starts_with_word after) (not_after language)))
  && (not (List.exists (ends_with_word before) (not_before language)))
  &&
  match (language, String.lowercase_ascii word) with
  | Signal.Lean, _ -> about_proofs && word.[0] = 'L' || starts_with_word after "4"
  (* ELIXIR in capitals is a European life-science network. *)
  | Signal.Elixir, "elixir" -> word <> "ELIXIR"
  (* Idris is also a name. *)
  | Signal.Other_functional, "idris" ->
      contains_any text [ "haskell"; "agda"; "dependent type"; "functional"; "coq"; "rocq"; "lean" ]
  | _ -> true

(* Text of an HTML or plain description, as separate sentences and list items. *)
let sentences text =
  let replace pattern by text = Str.global_replace (Str.regexp_case_fold pattern) by text in
  let text =
    text
    |> replace "</?\\(p\\|li\\|ul\\|ol\\|br\\|div\\|tr\\|td\\|h[1-6]\\)\\([ /][^>]*\\)?>" "\n\n"
    |> replace "<[^>]*>" " "
    |> replace "&nbsp;\\|&#160;\\|\xc2\xa0" " "
    |> replace "&#35;\\|&#x23;" "#"
    |> replace "&amp;" "&"
    |> replace "\\be\\.g\\." "eg"
    |> replace "\\bi\\.e\\." "ie"
    |> replace "\\b\\(mrs?\\|ms\\|dr\\|prof\\)\\." "\\1"
  in
  (* A wrapped line continues in lower case. Any other new line starts an item. *)
  Str.global_replace (Str.regexp "\n[ \t]*\\([a-z(]\\)") " \\1" text
  |> Str.split (Str.regexp "\n+\\|[.!?;][ \t\n]+\\|•\\|·")
  |> List.map String.trim
  |> List.filter (( <> ) "")

(* Words that turn a language into an example or a bonus. *)
let example_words =
  [
    "such as"; "eg"; "for example"; "like"; "or similar"; "or equivalent"; "or comparable"; "or a comparable";
    "or another"; "or other"; "and other"; "one of"; "any of"; "one or more"; "etc";
    "plus"; "nice to have"; "nice-to-have"; "nice-to-haves"; "bonus"; "advantage";
    "advantageous"; "desirable"; "tel que"; "tels que"; "telles que"; "un atout";
    (* What a product can read or check, not what its developers write. *)
    "support for"; "supports";
  ]

let other_languages =
  [
    "java"; "kotlin"; "python"; "golang"; "go"; "c"; "c++"; "c#"; "typescript"; "javascript";
    "ruby"; "swift"; "php"; "julia"; "matlab"; "perl"; "zig"; "solidity"; "nix"; "r"; "tcl";
    "verilog"; "systemverilog"; "systemc"; "vhdl"; "shell"; "bash"; "sql";
  ]

let long_list = 4

(* A list of only functional languages asks for functional programming.
   Rust is also in many lists of only systems languages, so there it is an example. *)
let is_long_list language sentence =
  let others = List.length (List.filter (contains sentence) other_languages) in
  let functional =
    List.length (List.filter (fun l -> contains_any sentence (phrases l)) Signal.all)
  in
  others + functional >= long_list && (others > 0 || language = Signal.Rust)

let strength_in language sentence =
  if contains_any sentence example_words || is_long_list language sentence
  then Mentioned
  else Main

(* Forums and boards that only list OCaml work. *)
let is_ocaml_source source =
  List.mem
    (String.lowercase_ascii (String.trim source))
    [ "ocaml.org jobs"; "ocaml discuss jobs"; "ocamlpro" ]

(* The languages of a listing with their strength, the most important first.
   Once one language is clearly used, languages that are only examples are dropped.
   Rust counts only when it is clearly used: it appears in many long lists. *)
let languages ?(source = "") ~title ~description () =
  let body = sentences description in
  let about_proofs = contains_any (title ^ "\n" ^ String.concat "\n" body) proof_words in
  let hits language text =
    List.concat_map (positions text) (phrases language)
    |> List.filter (is_language ~about_proofs language text)
    |> List.length
  in
  let found =
    List.filter_map
      (fun language ->
        let in_title = hits language title in
        let mentions =
          List.filter_map
            (fun sentence ->
              match hits language sentence with
              | 0 -> None
              | count -> Some (strength_in language sentence, count))
            body
        in
        let count = List.fold_left (fun total (_, n) -> total + n) in_title mentions in
        if in_title > 0 then Some (language, Title, count)
        else if List.exists (fun (strength, _) -> strength = Main) mentions
                || (language = Signal.Ocaml && is_ocaml_source source)
        then Some (language, Main, count)
        else if count > 0 && language <> Signal.Rust then Some (language, Mentioned, count)
        else None)
      Signal.all
  in
  let found =
    if found <> [] then found
    else if contains_any title general_phrases then [ (Signal.Other_functional, Title, 1) ]
    else if List.exists (fun sentence -> contains_any sentence general_phrases) body then
      [ (Signal.Other_functional, Mentioned, 1) ]
    else []
  in
  let clear = List.filter (fun (_, strength, _) -> strength <> Mentioned) found in
  (if clear = [] then found else clear)
  (* FVjobs lists Rust for code that is verified, not written, in the job. *)
  |> List.filter (fun (language, _, _) ->
         not (language = Signal.Rust && String.lowercase_ascii source = "fvjobs"))
  |> List.stable_sort (fun (_, a, m) (_, b, n) -> compare (rank b, n) (rank a, m))
  |> List.map (fun (language, strength, _) -> (language, strength))

let detect job =
  languages
    ~source:(Option.value job.Job.company ~default:"")
    ~title:job.Job.title
    ~description:(Option.value job.Job.description ~default:"")
    ()
