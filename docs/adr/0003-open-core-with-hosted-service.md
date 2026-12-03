# Open-core with a managed Hosted Service

The editor, UI, and Toolchain Adapters are open source and self-hostable, while the managed, sandboxed Full Check servers are offered as a Hosted Service. We chose this because sandboxed compiler servers have real running costs that a purely free self-hosted product would push onto each user, and self-hosters keep the full stack without paying for us. The Hosted Service keeps no user code after a check, and v1 has no accounts.
