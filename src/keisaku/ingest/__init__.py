"""The harvesters: deterministic parsers that read a project's own documents
and populate subsets of the record's fields. They parse; they never guess.

`repo` reads the cold facts (README, git, licence, package manifests),
`closeout` the state-summary block, and `description` the project's
`metadata/description.md`.
"""
