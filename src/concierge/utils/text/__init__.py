"""Free-text processing: HTML cleaning, PII masking and language detection.

All modules here are leaves: standard library plus one small third-party package, no database,
no services, no CLI, no tracing. This `__init__` is deliberately empty of imports, so
`from concierge.utils.text.pii import CommentMasker` does not load the language model (`py3langid`
and numpy). Import the submodule you need.
"""
