#!/usr/bin/env node
"use strict";

// Thin launcher: Radarhound is a Python package. This runs the matching
// release through uv, pipx, or a copy already installed for Python.

const { spawnSync } = require("node:child_process");

const version = require("../package.json").version;
const spec = process.env.RADARHOUND_SPEC || `radarhound==${version}`;
const args = process.argv.slice(2);

function missing(result) {
  return Boolean(result.error && result.error.code === "ENOENT");
}

function finish(result) {
  if (result.error) {
    console.error(`radarhound: could not start: ${result.error.message}`);
    process.exit(1);
  }
  process.exit(result.status === null ? 1 : result.status);
}

function run(command, commandArgs) {
  return spawnSync(command, commandArgs, { stdio: "inherit" });
}

function installedFor(python) {
  const probe = spawnSync(python, ["-c", "import radarhound"], { stdio: "ignore" });
  return !probe.error && probe.status === 0;
}

let result = run("uvx", ["--from", spec, "rh", ...args]);
if (!missing(result)) finish(result);

result = run("pipx", ["run", "--spec", spec, "rh", ...args]);
if (!missing(result)) finish(result);

for (const python of ["python3", "python"]) {
  if (installedFor(python)) {
    finish(run(python, ["-m", "radarhound.cli", ...args]));
  }
}

console.error(
  [
    "radarhound: no way to run the Python package was found.",
    "Install uv (https://docs.astral.sh/uv/), then run this command again.",
    "uv downloads the right Python by itself.",
  ].join("\n")
);
process.exit(1);
