# Roadmap

Open work, roughly in order of value. Each item is a good place to start; say
so on the issue before you begin, so two people do not do the same thing.

## Reach

- **GitHub pull requests.** `rh review --mr N` and `rh learn --from-gitlab`
  use `glab` and GitLab only. Local reviews (`rh review`, `rh follow`) work on
  any git repository. Add a `gh` client beside `radarhound/gitlab.py`.
- **Linux and macOS.** The tests pass on all three systems in CI, but real
  reviews with a real engine have only been run on Windows. Run `rh canary`
  and a review there, and report what breaks.
- **Really post the review.** `--post` prints the API calls and posts nothing.
- **More engines verified.** `gemini`, `qwen` and `kilo` ship as untested
  command templates; `agy` and `codex` ship with tools off. Run `rh canary`
  on each, fix the template, and record what you found.
- **PyPI release.** `.github/workflows/release.yml` publishes when a version
  tag is pushed. The first release is not out yet; until then the install is
  from GitHub.
- **npm launcher.** `npm/` holds a thin launcher that runs the PyPI release
  through uv or pipx. Publish it after the first PyPI release, then add it to
  the release workflow.

## Setup and integrations

- **One-command setup.** `rh setup`: a welcome banner, then init, canary and
  profile in one go, with a chooser for the tool you work in (Claude Code,
  Codex, Muse) that installs the right command files. Keep it standard
  library only, and silent when output is not a terminal.
- **A Claude Code skill.** One skill that carries the whole cycle (review,
  present the findings, record verdicts, fix, review again), so a user can
  say "review my branch" instead of typing a slash command.
- **Command files for other tools.** Codex and Muse equivalents of the
  `/rh-*` slash commands.
- **A self-hosted pull-request bot.** On top of GitHub pull-request support
  and real posting: review every new pull request, post one comment, fail a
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
