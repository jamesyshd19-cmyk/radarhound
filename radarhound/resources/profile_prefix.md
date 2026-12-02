You are documenting a software project from a scan of its files. Answer in plain prose.

Describe: what the software does (2-4 sentences), its main parts or layers, its high-risk domains
(for example money, authentication, permissions, data sync, migrations, concurrency), invariants its
docs or rules state (each with the file it came from), and where its specs live.

The scan JSON below lists the project's stack markers, test commands, rule sources, doc directories,
spec files, CI configs, host and skipped directories. Use it; do not invent files.

End your answer with a final fenced JSON block with exactly these keys:
{"high_risk": ["<glob>", ...], "spec_globs": ["<glob>", ...], "domains": ["<key>: <question>", ...]}
The globs name the risky areas and the spec locations. "domains" lists up to 6 high-risk areas of this project that the generic set (money, auth, schema, sync, concurrency, security) does not already name, each as a short snake_case key, a colon, and one yes/no question asking whether a change touches that area. If you found none, use empty arrays.
