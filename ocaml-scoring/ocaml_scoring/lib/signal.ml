(* The languages that qualify a role. Their names are also the website's filter. *)
type t =
  | Ocaml
  | Haskell
  | Rust
  | Scala
  | Elixir
  | Fsharp
  | Lean
  | Rocq
  | Other_functional

let all =
  [ Ocaml; Haskell; Rust; Scala; Elixir; Fsharp; Lean; Rocq; Other_functional ]

let name = function
  | Ocaml -> "OCaml"
  | Haskell -> "Haskell"
  | Rust -> "Rust"
  | Scala -> "Scala"
  | Elixir -> "Elixir/Erlang"
  | Fsharp -> "F#"
  | Lean -> "Lean"
  | Rocq -> "Rocq"
  | Other_functional -> "Other functional"
