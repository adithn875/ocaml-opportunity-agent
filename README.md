# OCaml Jobs

[![Tests](https://github.com/adithn875/ocaml-opportunity-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/adithn875/ocaml-opportunity-agent/actions/workflows/tests.yml)

A free, independent job board for functional programming: OCaml, Haskell, Rust,
Scala, Elixir, Erlang, F#, Lean, Rocq and other functional languages.

**Website:** https://ocaml-agent.pages.dev/

These roles are few and scattered across company pages, forums and mailing
lists. This project collects them once a day, keeps the ones where the person
will use a functional language, and publishes them. Every listing links to its
original source.

It runs entirely on free services: GitHub Actions, Cloudflare Pages, Supabase,
Groq and Telegram.

## How it works

```mermaid
flowchart LR
    S["Job sources"] --> C["Python collectors"]
    V["Visitor suggestions"] --> A["Owner approval"]
    C --> DB[("SQLite")]
    A --> DB
    DB --> O["OCaml scorer and filter"]
    O --> L["Language model scores"]
    L --> R["OCaml final ranking"]
    R --> SB[("Supabase")]
    SB --> W["Website"]
    R --> T["Telegram"]
```

A GitHub Actions workflow does this every day:

1. **Collect** roles from each source, and add approved suggestions.
2. **Filter** them with the OCaml scorer. It finds the functional languages that
   the work uses, and ignores look-alikes such as "lean team". Its list, in
   `ocaml-scoring/ocaml_scoring/lib/detect.ml`, is the only one: the tags, alerts
   and website follow it.
3. **Score** the remaining roles from 0 to 100 with a language model, once for
   how much the person will write a functional language, and once for practicality.
4. **Rank** them: `final = 0.7 × relevance + 0.3 × practicality`.
5. **Check** whether older job pages still exist, and mark closed roles.
6. **Publish** the list to Supabase and the website, and send Telegram messages.

The website hides roles that score below 35 for relevance. It shows a role as
current while its source still lists it. Posts from forums and mailing lists
stay online for ever, so those count as current for a limited time instead.

SQLite is the main copy of the data. It is kept in a separate private
repository between runs.

## Sources

| Source | How it is read |
|---|---|
| [OCaml.org jobs](https://ocaml.org/jobs) | Data file in the OCaml.org repository |
| [OCaml Discuss](https://discuss.ocaml.org/) jobs | Public JSON pages of the forum |
| [TYPES/announce](https://lists.seas.upenn.edu/pipermail/types-announce/) | Public mailing-list archive, job posts only |
| Hacker News "Who is hiring?" | Public search API, posts that use one of the languages |
| Jane Street | The company's public job data, language-related roles only |
| Harmonic, Axiom Math, Semgrep, Trilitech, Tweag, Ahrefs, Kronus, Obsidian Systems, Mercury, Supabase, Artificial, Nubank, MatX, Kpler, Tubi, Metabase, PagerDuty, Ledger, Latacora, Griffin, Co–Star, SmartRent, Mux, Duffel | Official Ashby, Greenhouse and Lever job feeds |
| OCamlPro, TrustInSoft, Frama-C, Inria, FP Launchpad | Their public job pages |
| [Vates](https://vates.tech/en/careers/) | Public careers page, roles that mention OCaml or XAPI |
| [FVjobs](https://jobs.typetheoryforall.com/) | Public-domain (CC0) data file, roles that use a functional language; Rust alone does not count |
| Visitors | The [Suggest a job](https://ocaml-agent.pages.dev/suggest) form, after approval |

To follow another employer that uses Ashby, Greenhouse or Lever, add one line to
`BOARDS` in `src/ocaml_agent/employer_boards_collector.py`.

`src/ocaml_agent/forum_collector.py` can also read the Elixir Forum and the
Haskell Discourse, but both are switched off: their terms do not allow it without
permission.

The roles a new source already has are not announced in alerts. If you make a
collector read more kinds of roles, give it a new name in `collect.py`, so that
its first run counts as a new source.

## Project layout

```text
src/ocaml_agent/       Collectors, scoring, ranking, sync and notifications (Python)
ocaml-scoring/         Language rules, filter and final ranking (OCaml)
web/                   The website (plain HTML, CSS and JavaScript)
supabase/migrations/   Database changes, applied in number order
.github/workflows/     Daily run, tests and website deployment
tests/                 Python tests
docs/                  Setup, release and recovery guides
```

## Run it locally

You need Python 3.11, OCaml with opam, and Node.js 24 for the website tests.

```bash
git clone https://github.com/adithn875/ocaml-opportunity-agent.git
cd ocaml-opportunity-agent

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt pytest

opam install yojson dune
(cd ocaml-scoring/ocaml_scoring && dune build)
mkdir -p data
```

Then run the steps in this order from the repository root:

```bash
export PYTHONPATH=src
python -m ocaml_agent.main collect              # Fetch roles into data/agent.db
python -m ocaml_agent.main deterministic-score  # Score by keyword
python -m ocaml_agent.main score --dry-run      # List roles for the language model
python -m ocaml_agent.main score                # Score them
python -m ocaml_agent.main rank --write         # Save the final scores
python -m ocaml_agent.main check-links          # Check older job pages
```

The `score` step needs a language model. For Groq, set `LLM_PROVIDER=groq` and
`GROQ_API_KEY`. Otherwise it uses an OpenAI-compatible server at
`http://localhost:20128/v1`, which you can change with `OMNIROUTE_BASE_URL`,
`OMNIROUTE_MODEL` and `OMNIROUTE_API_KEY`.

Never commit keys, `.env` files or databases.

## Test

```bash
PYTHONPATH=src python -m pytest -q
(cd ocaml-scoring/ocaml_scoring && dune test)
node --test web/*.test.mjs
```

GitHub runs all three on every push.

## Deploy your own copy

- [Supabase setup](docs/supabase.md)
- [Cloudflare Pages setup](docs/cloudflare-pages.md)
- [Release checklist](docs/release-checklist.md)
- [Backup and recovery](docs/backup-and-recovery.md)

The daily workflow also needs a private repository that holds `agent.db`. The
guides above list the secrets and variables it uses. Its state repository address
is written in `.github/workflows/agent.yml`, so change it in a fork.

## Contribute

- **Know a job we missed?** Use the [form](https://ocaml-agent.pages.dev/suggest).
- **Found a problem?** [Open an issue](https://github.com/adithn875/ocaml-opportunity-agent/issues).
- **Changing code?** Keep the pull request small and add a test. A new source
  must allow automated reading in its terms and `robots.txt`.

## Author

Adith N K, [@adithn875](https://github.com/adithn875)
