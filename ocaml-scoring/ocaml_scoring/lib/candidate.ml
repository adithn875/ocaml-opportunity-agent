type input = {
  title : string;
  description : string option;
  source : string option;
}

type decision = {
  accepted : bool;
  reason : string;
  languages : string list;
}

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

(* A role needs a qualifying language. Words such as "compiler" or "formal
   methods" are not enough on their own. *)
let decide job =
  let source = Option.value job.source ~default:"" in
  let languages =
    Detect.languages ~source ~title:job.title
      ~description:(Option.value job.description ~default:"")
      ()
    |> List.map (fun (language, _) -> Signal.name language)
  in
  let accept reason = { accepted = true; reason; languages } in
  let reject reason = { accepted = false; reason; languages } in
  if is_non_opportunity_title job.title then
    reject "title identifies an announcement or aggregate job list"
  else if String.lowercase_ascii (String.trim source) = "suggested" then
    accept "suggestion approved by the site owner"
  else if languages <> [] then
    accept ("names a functional language: " ^ String.concat ", " languages)
  else reject "no functional language is part of the listing"
