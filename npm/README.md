# radarhound

A code reviewer that runs on your machine, investigates the repository
instead of reading only the diff, and learns from your replies.

This npm package is a thin launcher. Radarhound itself is a Python package;
the launcher runs the matching release for you.

```text
npm install -g radarhound
rh --help
```

or, without installing:

```text
npx radarhound --help
```

## What it needs

One of these, tried in this order:

1. [uv](https://docs.astral.sh/uv/) (recommended; it downloads the right
   Python by itself)
2. pipx
3. Python 3.12 or newer with `radarhound` already installed

It also needs git and one coding-agent CLI, signed in (Claude Code by
default).

## Notes

- The launcher runs the release with the same version number as this package.
  Set `RADARHOUND_SPEC` to run something else, for example
  `git+https://github.com/mohammedsaif1990/radarhound`.
- If you use the Claude Code slash commands (`rh slash install`), install with
  `uv tool install radarhound` instead. The slash commands record where the
  package lives, and a launcher run lives in a cache that can be cleared.

Documentation: https://github.com/mohammedsaif1990/radarhound
