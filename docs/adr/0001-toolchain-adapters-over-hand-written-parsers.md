# Toolchain Adapters over hand-written parsers

Peak's Pipeline View gets its data from each language's real parser or compiler, wrapped in a Toolchain Adapter, not from Peak's own parsers. We chose this because the diagnostics a learner sees must match what their own build reports; a hand-written parser would drift from real behavior for every language. Tree-sitter is the fallback where no usable toolchain output exists.
