(* The score only decides which roles the language model reads first. *)
let weight = function
  | Detect.Title -> 50
  | Detect.Main -> 30
  | Detect.Mentioned -> 15

let total languages =
  List.fold_left (fun score (_, strength) -> score + weight strength) 0 languages

let breakdown languages =
  List.map (fun (language, strength) -> (language, weight strength)) languages
