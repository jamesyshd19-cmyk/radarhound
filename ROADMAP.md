# Roadmap

Open work, roughly in order of value. Each item is a good place to start; say
so on the issue before you begin, so two people do not do the same thing.

## Reach

- **Learn from GitHub pull requests.** `rh review --pr N --post` reviews a
  pull request and posts one comment, but `rh learn --from-gitlab` (learning
  from a review bot's findings and your replies) is GitLab only. Add
  `rh learn --from-github` on top of `radarhound/github.py`.
- **Linux and macOS.** The tests pass on all three systems in CI, but real
  reviews with a real engine have only been run on Windows. Run `rh canary`
  and a review there, and report what breaks.
- **Post on GitLab.** On GitHub `--post` writes one comment; on GitLab it
  still prints the `glab` calls and posts nothing.
- **More engines verified.** `gemini`, `qwen` and `kilo` ship as untested
  command templates; `agy` and `codex` ship with tools off. Run `rh canary`
  on each, fix the template, and record what you found.

## Setup and integrations

- **Slash commands for Codex and OpenCode.** `rh setup` installs the skill
  for both, but the `/rh-*` shortcuts exist only for Claude Code.
- **Arrow-key chooser.** `rh setup` asks for a number today.
- **A self-hosted pull-request bot.** On top of `rh review --pr N --post`:
  review every new pull request, fail a
  merge check on a Critical or Major finding, and ship a Docker image, a
  GitHub Action and a GitLab CI template.
- **A challenger from another model family.** Let the verify pass run on a
  different model family from the hunt pass, and measure whether that drops
  more false findings.

## Review quality

- **Arithmetic order on money paths.** A round-then-multiply defect (shares
  that no longer add up to the total) was missed. Add a hunt question for
  "does the split still add up", and a seeded case to the eval set.
- **Symbols that cannot resolve.** New test code that names a type or import
  that does not exist is only caught by a prompt question today. Resolve the
  symbols against an index instead, without a build.
- **A public eval set.** The answer key used so far is from a private
  project. A small open one (seeded defects in an open repository) would let
  anyone score a change with `rh eval`.

## Robustness

- **An engine that cannot start.** A start failure (for example out of
  memory) should stop the pass at the first call, not after
  `engine_fail_streak` calls.
- **Cap parallel calls by free memory.**

## Housekeeping

- Docstrings and some test names carry batch tags such as `B24`. They are the
  order the features were built in and mean nothing else; remove them as you
  touch a file.
