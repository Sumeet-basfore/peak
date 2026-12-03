# Full Check never executes user code

The server-side Full Check runs only parsers and type-checkers, never the user's program, build scripts, procedural macros, or install hooks. We chose this because Peak hosts sandboxed compilers for anyone on the internet, and running code at compile time would turn every sandbox gap into a server compromise. The cost is that some real projects, such as Cargo crates that depend on build scripts, won't fully analyze; v1 targets single files, which rarely need them.
