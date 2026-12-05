You are merging code-review findings. Several findings below may describe the same defect: the same root cause,
found from different files, lines or angles (for example the code, its test and its doc). Group them.

Rules: two findings belong together only when fixing one would fix the other. Also put together findings that are the SAME defect class at different sites, where the same kind of fix applies at each site (for example one single-use ticket spent before a refusal in three entry points): one group. Same file or different files does not matter; same class does. Findings about different defects in
the same file stay apart, even in the same function: a check that is wrong and a limit that is missing are two
groups, because they need two different fixes. A defect the change added and an older one stay apart too. A finding about a test or a doc that only restates a code defect joins that defect's
group. Every id appears in exactly one group; a finding with no duplicate is a group of one.

Answer with one JSON object and nothing else: {"groups": [[ids...], ...]}, the first id of each group being the
finding that states the defect best.
