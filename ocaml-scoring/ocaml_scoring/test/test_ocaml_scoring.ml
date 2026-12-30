open Ocaml_scoring

let test_languages ?source title description expected =
  let found =
    List.map
      (fun (language, _) -> Signal.name language)
      (Detect.languages ?source ~title ~description ())
  in
  Printf.printf "%s | %s -> [%s]\n" title description (String.concat ", " found);
  assert (found = expected)

let test_language_rule () =
  (* Each language, in the title or in the text. *)
  test_languages "OCaml Developer" "" [ "OCaml" ];
  test_languages "Engineer" "You will write OxCaml." [ "OCaml" ];
  test_languages "Engineer" "Design chips in Hardcaml." [ "OCaml" ];
  test_languages "Engineer" "You write Haskell daily." [ "Haskell" ];
  test_languages "Engineer" "We are willing to teach you Haskell." [ "Haskell" ];
  test_languages "Backend Engineer (Scala)" "" [ "Scala" ];
  test_languages "Erlang Developer" "" [ "Elixir/Erlang" ];
  test_languages "Engineer" "Our services are written in Elixir." [ "Elixir/Erlang" ];
  test_languages "Quant Developer" "Build pricing tools in F#." [ "F#" ];
  test_languages "Ingénieur preuve" "Développer des preuves en Coq." [ "Rocq" ];
  test_languages "Developer" "Work on our Clojure services." [ "Other functional" ];
  test_languages "Developer" "Our front end is PureScript." [ "Other functional" ];
  test_languages "Researcher" "Proofs in Agda." [ "Other functional" ];
  test_languages "Engineer" "Strong functional programming skills." [ "Other functional" ];
  test_languages "Développeur" "Programmation fonctionnelle." [ "Other functional" ];

  (* Subjects that no longer qualify, and Isabelle alone. *)
  test_languages "Compiler Engineer" "Build an LLVM compiler in C++." [];
  test_languages "Formal Methods Engineer" "Static analysis and formal verification." [];
  test_languages "Proof Engineer" "Proofs in Isabelle." [];

  (* A named language replaces the general phrase. *)
  test_languages "Engineer" "Functional programming in Haskell." [ "Haskell" ];

  (* Lean: the proof assistant, not the way of working. *)
  test_languages "Proof Engineer" "Formalise theorems in Lean." [ "Lean" ];
  test_languages "Lean 4 Engineer" "" [ "Lean" ];
  test_languages "Lean Together 2027" "" [ "Lean" ];
  test_languages "Researcher" "Lean, Rocq and Isabelle." [ "Lean"; "Rocq" ];
  test_languages "Lean Manufacturing Engineer" "Lean production." [];
  test_languages "Engineer" "We are a lean team and use lean management." [];
  test_languages "Engineer" "Lean into hard problems in formal verification." [];
  test_languages "Verification Engineer" "Formal verification in a lean team." [];
  test_languages "Head of Operations" "Lean Six Sigma and theorem of constraints." [];

  (* Names of people, places and other things. *)
  test_languages "Site Engineer" "Work in Haskell, TX for the Haskell Company." [];
  test_languages "Assistant" "Report to Dr. Haskell." [];
  test_languages "Engineer" "Earn customer trust. Robust, scalable systems." [];
  test_languages "Coatings Engineer" "Rust prevention and rust-proof paint." [];
  test_languages "Data Manager" "Part of the ELIXIR network." [];
  test_languages "Usher" "Opera at La Scala." [];
  test_languages "Assistant" "Work with Idris Khan." [];
  test_languages "Developer" "C# and .NET services." [];
  test_languages "Developer" "Services in C#/F#." [ "F#" ];
  test_languages "Developer" "Read the pdf# anchor." [];

  (* Rust must be used, not listed. *)
  test_languages "Rust Engineer" "" [ "Rust" ];
  test_languages "Engineer" "Our engine is written in Rust." [ "Rust" ];
  test_languages "Engineer" "Know Java, Python, Go, Rust or C++." [];
  test_languages "Engineer" "A modern language such as Rust." [];
  test_languages "Engineer" "Rust is a plus." [];
  test_languages "Recruiter" "With support for C, Verilog, and Rust, our tool checks code." [];
  test_languages "Engineer" "Shipped production Elixir, Haskell, Scala or Clojure."
    [ "Haskell"; "Scala"; "Elixir/Erlang"; "Other functional" ];
  test_languages ~source:"FVjobs" "Proof Engineer" "Tools and topics: Lean, Rust." [ "Lean" ];
  test_languages ~source:"FVjobs" "Verus Engineer" "Verify Rust code." [];

  (* Examples count only when no language is clearly used. *)
  test_languages "Engineer" "A language such as Haskell or Scala." [ "Haskell"; "Scala" ];
  test_languages "OCaml Engineer" "Knowing a language like Haskell helps." [ "OCaml" ];
  test_languages "Engineer" "We write Scala.\nHaskell is a plus." [ "Scala" ];
  test_languages "Engineer (Elixir)" "We use Rust. We love Rust." [ "Elixir/Erlang"; "Rust" ];

  (* HTML: links do not count, list items stay separate, "#" may be escaped. *)
  test_languages "Engineer" "<a href=\"https://haskell.org\">site</a>" [];
  test_languages "Engineer" "<ul><li>Java</li><li>Go</li><li>C++</li><li>Rust</li></ul>" [ "Rust" ];
  test_languages "Engineer" "<p>We use F&#35;.</p>" [ "F#" ];
  (* A wrapped line is one sentence. *)
  test_languages "Engineer" "You know a language\nsuch as Rust." [];

  (* Sources that only list OCaml work. *)
  test_languages ~source:"OCaml.org jobs" "Compilation engineer" "" [ "OCaml" ];
  test_languages ~source:"OCaml Discuss Jobs" "Engineer for Catala" "A compiler." [ "OCaml" ];
  test_languages ~source:"OCamlPro" "Heuristique d'inlining" "Un stage." [ "OCaml" ];

  (* Whole words only, next to punctuation, line breaks and accents. *)
  test_languages "Cleaner" "Clean, leaning, coquette, scalability, trusted." [];
  test_languages "Engineer" "(OCaml)\nCoq/Haskell" [ "OCaml"; "Haskell"; "Rocq" ];
  print_endline "All language tests passed!"

let test_score title description expected =
  let job = Job.{ title; company = None; description = Some description; location = None } in
  assert (Scoring.total (Detect.detect job) = expected)

let test_scores () =
  test_score "OCaml Engineer" "Work on OCaml." 50;
  test_score "Engineer" "You write Haskell." 30;
  test_score "Engineer" "Haskell is a plus." 15;
  test_score "Engineer" "Our back end is Scala. Our tools are Haskell." 60;
  test_score "Compiler Engineer" "Compilers and formal methods." 0;
  print_endline "All scoring tests passed!"

let test_candidate title description source accepted reason languages =
  let decision = Candidate.decide Candidate.{ title; description; source } in
  Printf.printf "Candidate: %s -> %b\n" title decision.accepted;
  assert (decision = Candidate.{ accepted; reason; languages })

let not_a_job = "title identifies an announcement or aggregate job list"
let no_language = "no functional language is part of the listing"

let test_candidates () =
  test_candidate "OCaml Developer" None None true "names a functional language: OCaml"
    [ "OCaml" ];
  test_candidate "Engineer" (Some "Haskell and Scala services.") (Some "Mercury") true
    "names a functional language: Haskell, Scala" [ "Haskell"; "Scala" ];
  test_candidate "Compiler Engineer" (Some "Formal methods.") None false no_language [];
  test_candidate "Postdoc" (Some "Type systems.") (Some "TYPES/announce") false no_language [];
  test_candidate "Trader" (Some "Trade options.") (Some "Jane Street") false no_language [];
  test_candidate "Computer Scientist" None (Some "OCaml.org jobs") true
    "names a functional language: OCaml" [ "OCaml" ];
  test_candidate "" (Some "   ") None false no_language [];
  (* The owner's approval is enough, whatever the short text says. *)
  test_candidate "Compiler Engineer" None (Some "Suggested") true
    "suggestion approved by the site owner" [];
  (* Announcement and aggregate-list titles take priority. *)
  test_candidate "[ANN] HOL Light released to OPAM" None None false not_a_job [];
  test_candidate "Spontaneous Application" None (Some "OCaml.org jobs") false not_a_job
    [ "OCaml" ];
  test_candidate "Awesome Functional Programming Jobs" None None false not_a_job
    [ "Other functional" ];
  test_candidate "Available for Hire: OCaml engineer" None None false not_a_job [ "OCaml" ];
  print_endline "All candidate tests passed!"

let raises_invalid_argument callback =
  match callback () with
  | exception Invalid_argument _ -> true
  | _ -> false

let test_final_ranking () =
  let calculate = Final_ranking.calculate in
  assert (calculate ~technical_score:95.0 ~practicality_score:70.0 = 87.5);
  assert
    (calculate ~technical_score:1.0 ~practicality_score:2.0
    = 1.2999999999999998);
  assert (calculate ~technical_score:0.0 ~practicality_score:100.0 = 30.0);
  assert (calculate ~technical_score:100.0 ~practicality_score:0.0 = 70.0);
  assert
    (raises_invalid_argument (fun () ->
         calculate ~technical_score:(-0.1) ~practicality_score:70.0));
  assert
    (raises_invalid_argument (fun () ->
         calculate ~technical_score:70.0 ~practicality_score:100.1));
  print_endline "All final-ranking tests passed!"

let () =
  test_language_rule ();
  test_scores ();
  test_candidates ();
  test_final_ranking ()
