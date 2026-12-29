# Sapphire Rust frontend and emitter design

This document specifies the architecture, crate boundaries, verification
strategy, and design rationales for **Stage 2** (porting Sapphire's lexer,
parser, semantic analyzer, and AST-to-MIR lowerer to Rust) and optional
**Stage 3** (Rust-hosted Lua and Python emitters).

It is the companion document to [mir_design.md](mir_design.md), which specifies
the SemVer-versioned Mid-level Intermediate Representation (MIR) contract and
Stage 1 native backend decisions (**ADRs 1–5**). Architectural decisions in
this document continue the numbering as **ADRs 6–10**.

## Goals and non-goals

### Goals

* **Zero-JSON native compilation:** Compile `.sp` source directly into an
  in-memory `MirProgram` inside `compiler/`, eliminating Python startup,
  ANTLR4 Python parsing overhead, and `.smir.json` serialization latency on
  `-t native` and `-t llvm` builds.
* **100% backwards-compatible semantics:** Preserve exact language semantics,
  diagnostic `ErrorCode`s, source spans, and canonical MIR output relative to
  the battle-tested Python frontend (`sapphire/`).
* **Staged differential proof at every boundary:** Verify parity incrementally
  at the token (`lex`), AST (`ast`), semantic diagnostic (`sema`), and
  canonical MIR (`mir`) layers before cutting over any user-facing command.
* **100% safe compiler crates:** Enforce `#![forbid(unsafe_code)]` across every
  new frontend and emitter crate under `compiler/`, keeping all `unsafe` code
  isolated to Miri-checked `sapphire-runtime`.
* **Preserve Python/Rust coexistence:** Keep `sapphire/` working without
  disruption for Python/Lua/Love2D transpilation, the `pygls` LSP server, and
  the Pyodide browser playground while Stage 2 rolls out—leaving long-term
  coexistence vs. retirement as an explicit later decision.

### Non-goals

* **Language redesign during the port:** Stage 2 does not change Sapphire's
  type system, scope-bound exclusivity rules, or syntax; semantic parity
  against [SPEC.md](SPEC.md) and `sapphire/semantics/` is strictly enforced.
* **Upfront incremental IDE query engine:** Stage 2 does not introduce `salsa`
  or rewrite the VS Code LSP server; those remain decoupled follow-ons.
* **Replacing `grammar/Sapphire.g4` as the human-readable spec:** The ANTLR4
  grammar stays in the repository as the readable reference specification and
  drives the Python reference oracle.

## Pipeline architecture across Stages 1–3

Stage 1 (merged on `main`) established the clean seam at `MirProgram`
([mir_design.md](mir_design.md)). Stage 2 replaces only the left-hand side of
that seam for native compilation, while optional Stage 3 reuses the same Rust
Typed AST and `SemanticContext` to emit Lua and Python:

```mermaid
flowchart LR
    subgraph Stage1["Stage 1 (Implemented on main)"]
        PYF["Python Frontend\n(ANTLR4 + 6 Semantic Passes)"] --> JSON[".smir.json"]
        JSON --> MIR["sapphire-mir +\nsapphire-mir-passes"]
        MIR --> LLVM["sapphire-llvm +\nsapphire-runtime"]
    end

    subgraph Stage2["Stage 2 (Rust Frontend)"]
        RS_LEX["sapphire-parser\n(Lexer + RD/Pratt AST)"] --> RS_SEMA["sapphire-semantics\n(6 Passes + SemanticContext)"]
        RS_SEMA --> RS_MIR["sapphire-frontend-mir"]
        RS_MIR -. "In-memory MirProgram" .-> MIR
    end

    subgraph Stage3["Optional Stage 3 (Rust Emitters)"]
        RS_SEMA -->|"Typed AST + LoweringPlanner"| LUA["sapphire-emit-lua\n(Lua 5.1 / LuaJIT / Love2D)"]
        RS_SEMA -->|"Typed AST + LoweringPlanner"| PYE["sapphire-emit-py\n(Python 3.12+)"]
    end
```

## Workspace layout and crate dependency DAG

Following **ADR-1** in [mir_design.md](mir_design.md) and
[compiler/AGENTS.md](../compiler/AGENTS.md), all new crates live in the flat
`compiler/sapphire-*` layout with explicit `[lib] path = "lib.rs"` targets,
colocated `*_test.rs` unit tests, Google Rust Style Guide conventions, and
`#![forbid(unsafe_code)]`:

| Crate | Stage | Responsibility | Direct Workspace Dependencies |
| :--- | :--- | :--- | :--- |
| `compiler/sapphire-parser/` | Stage 2 | UTF-8 lexer, f-string tokenization, recursive-descent and Pratt parser, AST, `SourceSpan`, syntax recovery, canonical AST JSON | None |
| `compiler/sapphire-semantics/` | Stage 2 | Module resolver, symbol table, type system, 6 semantic passes, NLL exclusivity/arena/RAII checkers, `LoweringPlanner`, lints, shared `ErrorCode` diagnostics | `sapphire-parser` |
| `compiler/sapphire-frontend-mir/` | Stage 2 | Typed AST and `SemanticContext` lowering directly to in-memory `MirProgram` | `sapphire-parser`, `sapphire-semantics`, `sapphire-mir` |
| `compiler/sapphire-emit-lua/` | Stage 3 (opt.) | Lua 5.1 / LuaJIT / Love2D codegen, V3 source maps, `--dev` hot-reload, embedded `_sapphire_runtime.lua` | `sapphire-parser`, `sapphire-semantics` |
| `compiler/sapphire-emit-py/` | Stage 3 (opt.) | Python 3.12+ codegen (`__slots__`, PEP 701 f-strings), embedded `_sapphire_runtime.py` | `sapphire-parser`, `sapphire-semantics` |
| `compiler/sapphire-native/` | Stage 1→2 | Unified Rust CLI driver (`dump-tokens`, `dump-ast`, `check`, `dump-mir`, `emit-ll`, `build`) | All active compiler crates |

Notice the strict layering: `sapphire-mir`, `sapphire-mir-passes`,
`sapphire-llvm`, and `sapphire-runtime` take **zero** dependencies on the
frontend crates, preserving clean modularity and fast incremental builds.

## Stage 2 component designs

### `sapphire-parser`: Lexer, AST, and recovery

* **UTF-8 lexer with explicit interpolation stack:** Tokenizes all Sapphire
  keywords, literals, operators, and comments/trivia with byte offsets plus
  1-based `(line, col)` spans. Nested f-string expressions (`f"a {f\"b {x}\"}"`)
  are handled inline via a lightweight brace-depth stack inside the lexer
  rather than swallowing the whole literal as one opaque token and spawning
  nested sub-parsers.
* **Recursive-descent and Pratt parser:** Top-level items (`import`, `export`,
  `struct`, `proto`, `trait`, `impl`, `enum`, `func`, module-level `let`/`var`,
  `@extern`, `@export`, `@test`) and statements (`let`, `var`, assignments,
  `if`, `if let`/`if var`, `guard`, `while`, `for`, `match`, `return`, `break`,
  `continue`, `yield`) use explicit recursive descent. Expressions use Pratt
  precedence climbing to handle unary/binary precedence, postfix chains
  (`.field`, `?.field`, `[idx]`, `call(name = val)`), `clone`/`copy`/`move`,
  nil-coalescing (`??`), ternary (`? :`), casts (`as`), and `match`
  expressions cleanly.
* **Generic `<T>` and struct-literal disambiguation:** Uses explicit, bounded
  lookahead after dotted paths (`identifierPath`) and expression prefixes to
  distinguish generic type arguments (`Stack<int>`, `id<int>(x)`) from `<` /
  `>` comparisons and struct initializers (`Point { x = 1, y = 2 }`) from
  statement blocks (`if cond { ... }`) without requiring a separate turbofish
  token in Sapphire source.
* **Syntax error recovery:** Synchronizes on statement terminators (`;`) and
  block boundaries (`{`, `}`) with direct knowledge of the active parser rule,
  emitting diagnostics matching `testing/diagnostics/syntax_error.expected`
  rather than aborting on the first unexpected token.
* **Canonical AST JSON (`dump-ast --json`):** Emits a deterministic structural
  JSON tree matching `sapphire dump-ast --json` so `tools/diff_frontend.py
  --stage ast` can diff Python and Rust parse trees directly.

### `sapphire-semantics`: Faithful multi-pass pipeline

`sapphire-semantics` mirrors the battle-tested pass order of
`sapphire/semantics/` (43 non-test modules, ~28.3k LOC) and produces an
immutable `SemanticContext` indexed by `NodeId`:

1. **Pass 0 — Module resolution (`ModuleResolver`):** Resolves transitive
   `import` graphs, detects import cycles, enforces `export { ... }` visibility
   manifests, and loads `std.*` / `lib.love2d.*` declarations.
2. **Pass 1 — Global declarations (`DeclarationPass`):** Registers module
   structs, protos, traits, enums, functions, globals, and `@extern` symbols
   within Sapphire's unified per-scope namespace.
3. **Pass 2 — `impl` signatures and trait conformance (`ImplRegistrar`):**
   Registers methods, constructors (`__init__`), destructors (`__del__`),
   `__copy__`, default trait methods, and verifies trait method signatures.
4. **Pass 3 — Layout and constant evaluation (`StructLayoutPass`,
   `ConstEval`):** Rejects infinite-size recursive value structs, computes
   canonical field layouts (flattening embedded structs/protos), evaluates
   fixed-array sizes (`[T; N]`), and checks enum discriminants.
5. **Pass 3.5 — Monomorphized generics (`GenericsPass`):** Instantiates generic
   structs, traits, `impl` blocks, and functions with call-site type inference
   using identical mangled names (`generics_mangle`) so MIR symbol names match
   Python byte-for-byte.
6. **Pass 4 — Type checking and safety analyses (`TypeChecker`, `BorrowChecker`,
   `ArenaChecker`, `OwnershipChecker`):** Enforces Sapphire's static guarantees:
   * Strict lexical no-shadowing across blocks, `if let`/`guard let`, `for`
     loops, function/method/lambda parameters, module declarations/built-ins,
     and generic type parameters (`E_DUPLICATE_SYMBOL` with `RelatedSpan` to
     the outer declaration; sibling scopes, `_`, and `clone { self... }`
     exempt).
   * Local type inference, bidirectional lambda/optional inference, exhaustive
     `match` checks, and `guard` narrowing.
   * Lifetime-annotation-free scope-bound exclusivity, non-lexical lifetime
     (NLL) scoped local borrows (`let`/`var x = map.get(k)`), interprocedural
     `self`-field projection, collection iteration freeze, and reentrancy
     checks.
   * Lexical `Arena` outlives and LIFO escape checks for `proto` graphs.
   * Move-only RAII (`__del__`), implicit owning-sink moves, use-after-move,
     and conditional-move drop flags.
7. **Pass 5 — Lowering plans and lints (`LoweringPlanner`, `Lints`):**
   Populates all `SemanticContext` side-tables required by both MIR lowering
   and scripting emitters (`node_types`, `call_resolutions`,
   `member_resolutions`, `struct_init_plans`, `canonical_struct_fields`,
   `closure_captures`, `block_destructibles`, `implicit_moves`,
   `borrowed_decls`, `return_lowering_plans`, `guard_lowering_plans`,
   `string_concats`, `coroutine_yields`, `default_trait_members`), plus static
   lints.

### Shared `ErrorCode` catalog

The 31 stable diagnostic codes in `sapphire/common/error_codes.py` are
extracted into a single checked-in JSON manifest (`error_codes.json`) listing
each code's stable string ID, severity, short summary, and `sapphire explain`
documentation. Both Python and Rust load/validate against this manifest, making
`ErrorCode` drift between frontends structurally impossible.

### `sapphire-frontend-mir`: Direct in-memory MIR lowering

`sapphire-frontend-mir` consumes the Rust Typed AST and `SemanticContext`
side-tables and builds `sapphire_mir::MirProgram` directly in memory—mirroring
`sapphire/mir/lowerer*.py` (23 non-test modules, ~19.4k LOC) with zero JSON
encoding or decoding.

Because `sapphire-mir` already defines the canonical pretty-printer
(`print_mir`) and structural/dataflow verifier (`verify_program`), the output
of `sapphire-frontend-mir` can be compared **byte-for-byte** against Python's
`sapphire dump-mir` across the entire corpus before passing directly into
`sapphire-mir-passes` and `sapphire-llvm`.

## Staged differential verification harness (`tools/diff_frontend.py`)

Just as [diff_compiler.py](../tools/diff_compiler.py) anchored Stage 1 across
Phases 0–7, Stage 2 begins (in Sub-phase 8.0) by building a dedicated parallel
Python-vs-Rust frontend oracle at `tools/diff_frontend.py` (with colocated
`tools/diff_frontend_test.py`):

| Stage flag | Python oracle | Rust candidate | Equivalence criterion | Corpus |
| :--- | :--- | :--- | :--- | :--- |
| `--stage lex` | ANTLR4 token stream | `sapphire-native dump-tokens` | Exact normalized `(kind, lexeme, line, col)` sequence including f-string interpolation delimiters | 53 E2E fixtures, 75 `.sp` sample files, lexer unit tests |
| `--stage ast` | `sapphire dump-ast --json` | `sapphire-native dump-ast --json` | Exact canonical AST JSON structure and syntax-error `{code, line, col}` locations | 53 E2E fixtures, 75 `.sp` sample files, negative syntax fixtures |
| `--stage sema` | `sapphire check --json` + metadata dump | `sapphire-native check --json` + metadata dump | Exact `{ok, errors: [{code, severity, line, col}], warnings: [...]}` and key `SemanticContext` side-tables | Positive/negative `sapphire/semantics/*_test.py` corpus, `testing/diagnostics/*.expected`, 53 E2E fixtures, 75 samples |
| `--stage mir` | `sapphire dump-mir` (Python lowerer) | `sapphire-native dump-mir` (Rust lowerer) | **Byte-identical canonical printed MIR** plus clean `mir_verify` | 53 E2E fixtures, 75 `.sp` sample files (31 portable executables) |

Developer ergonomics built into `tools/diff_frontend.py` from day one:

* `--fixture <file.sp>` for 1–3 second single-file inner-loop debugging.
* `--dump-diff` to print a unified diff on the first mismatching token, AST
  node, diagnostic, or MIR block.
* `-j <workers>` parallel execution across fixtures, integrated into
  `pipenv run check-mir` and `.github/workflows/{ci,release}.yml`.

## Optional Stage 3: Rust-hosted Lua and Python emitters

Once Stage 2 completes, porting the scripting backends becomes an optional,
self-contained Stage 3 (`sapphire-emit-lua` and `sapphire-emit-py`):

* **Single native binary distribution:** Developers (especially Love2D game
  teams on macOS, Windows, and Linux) gain a single zero-dependency binary that
  can target Lua/Love2D, Python, and native LLVM without installing Python or
  Pipenv.
* **Compile-time speed:** Multi-file Love2D `--dev` hot-reload and `@test`
  suites transpile 10–50x faster than CPython + ANTLR4.
* **Embedded runtime sources:** Both crates embed `_sapphire_runtime.lua`,
  `_sapphire_runtime.py`, and stdlib shims via `include_str!()` directly from
  the single source-of-truth files in `sapphire/lib/` and `sapphire/code_gen/`,
  preventing runtime helper divergence.
* **LuaJIT trace-compilation gate:** `sapphire-emit-lua` must preserve every
  invariant documented in [compiler.md](compiler.md) (VM-wide `_G._SP_RT`
  singleton, zero hot-path `FNEW` closures/IIFEs, unboxed non-reassigned
  container `var` parameters, specialized `Struct._copy`, and module-local
  helper caching) and is gated on zero new trace aborts (`jit_aborts`) in
  [bench_transpilers.py](../testing/perf/bench_transpilers.py).

### Independent post-Stage-3 ecosystem components

Two non-compiler components still depend on Python today and are deliberately
kept separate from Stage 2 and Stage 3:

1. **LSP server (`sapphire/lsp/`):** Currently uses `pygls`. An optional future
   `compiler/sapphire-lsp/` (via `tower-lsp`) would bundle instant native
   hover, completion, diagnostics, and quick-fix actions into the VS Code
   extension.
2. **Web playground (`web/`):** Currently bundles `sapphire/` for browser
   execution via Pyodide. Compiling `sapphire-parser`, `sapphire-semantics`,
   and `sapphire-emit-{py,lua}` to `wasm32-unknown-unknown` (`wasm-bindgen`)
   would enable an instant-load (~500 KB) compiler bundle in the browser
   (while retaining Pyodide or Fengari solely to execute emitted scripts if
   desired).

## Architectural decision records (ADRs 6–10)

### ADR-6: Hand-written recursive descent and Pratt parser

We evaluated three Rust parser implementation strategies against
`grammar/Sapphire.g4`:

| Option | Pros | Cons |
| :--- | :--- | :--- |
| **Hand-written recursive descent + Pratt (chosen)** | Zero generator/runtime dependencies; fast `rustc` builds; crisp syntax error recovery matching `testing/diagnostics/`; clean handling of nested f-strings, `<T>` vs. `<` disambiguation, and `?.`/`??`/`?=`; trivial `wasm32` compilation | Must stay synchronized with `grammar/Sapphire.g4` (enforced in CI by `tools/diff_frontend.py --stage ast`) |
| **Parser generator (`antlr4rust` or `lalrpop`)** | Grammar file directly drives parse tables | `antlr4rust` lags upstream ANTLR4 and emits heavy, unidiomatic Rust with awkward error customization; `lalrpop` requires rewriting `.g4` into LR(1) and fights `<T>` vs. comparison and f-string lexer modes |
| **Parser combinators (`chumsky` / `winnow`)** | Concise grammar combinators; decent recovery (`chumsky`) | Deep generic type trees slow down `rustc` compilation and yield opaque compiler errors; harder to match exact `CustomErrorListener` spans and debug ambiguities |

* **Decision:** Implement a hand-written UTF-8 lexer, recursive-descent
  declaration/statement parser, and Pratt expression parser in
  `compiler/sapphire-parser/`, using `grammar/Sapphire.g4` as the normative
  reference specification.
* **Rationale:** Sapphire's grammar is compact and LL-friendly. Hand-written
  parsing gives full control over error recovery, f-string nesting, generic
  disambiguation, and future incremental/LSP parsing with zero external
  parser-runtime crates.

#### Why hand-written recursive descent and Pratt improve on ANTLR4

ANTLR4 was an ideal prototyping tool in `0.1.x`—it let Sapphire's grammar
evolve quickly from a single 464-line `.g4` file. Moving to a hand-written
recursive-descent and Pratt parser in Rust is not just a language port; it
eliminates five concrete architectural limitations of the existing ANTLR4
pipeline:

1. **Single-pass AST construction vs. 9.5k LOC of generated CST machinery:**
   Today's Python parser generates **9,551 lines of ANTLR4 boilerplate**
   (`SapphireLexer.py`, `SapphireParser.py`, `SapphireListener.py`,
   `SapphireVisitor.py`) backed by the general-purpose ALL(*) ATN simulator and
   prediction-DFA caches. Every parse first allocates a full concrete syntax
   tree (CST) of `ParserRuleContext` objects and then traverses it a second
   time in `ASTBuilder` (`ast_builder.py` and `ast_builder_exprs.py`) to build
   Sapphire's AST. A hand-written recursive-descent parser constructs the typed
   AST directly in a single linear pass with zero intermediate CST nodes,
   yielding orders-of-magnitude lower allocation overhead and parse latency.
2. **Context-aware syntax diagnostics vs. post-hoc token-stream surgery:**
   ANTLR4's generic ALL(*) engine reports low-level failures (`mismatched input
   ...`, `no viable alternative at input ...`) without knowing what higher-level
   construct the programmer intended. To deliver helpful messages, Sapphire had
   to maintain a **568-line post-hoc rewriter**
   ([error_listener.py](../sapphire/parser/error_listener.py)) that walks
   backward and forward through the raw token stream *after* parsing fails—for
   example, scanning up to 30 tokens backward across matched `{`/`}` braces to
   detect a missing `;` after a `match` expression, peeking adjacent tokens to
   flag foreign `fn`/`def`/`class`/`const` keywords, or remapping `missing ';'
   at ...` back onto the previous line. In a hand-written recursive-descent
   parser, the call stack *is* the syntactic context (`parse_match_expr`,
   `parse_stmt`, `parse_decl`), so Sapphire-specific messages, expected-token
   hints, and error recovery happen directly at the failure site with far less
   brittle heuristic code.
3. **Inline f-string lexing vs. spawning nested sub-parsers:**
   Because ANTLR4's lexer in [Sapphire.g4](../grammar/Sapphire.g4) swallows an
   entire `f"...{expr}..."` literal (including nested `f"..."` strings and
   comments via recursive `fragment FSTRING_INTERP`) as one opaque
   `INTERPOLATED_STRING_LIT` token, `ast_builder_exprs.py`
   (`_parse_interpolated_string` and `_parse_fstring_subexpr`) has to re-scan
   the string text by hand, **instantiate a fresh `SapphireLexer` and
   `SapphireParser` for every `{...}` interpolation**, and manually translate
   inner line/column offsets back to the outer file. A hand-written lexer with
   a small brace-depth mode stack tokenizes string text and embedded `{...}`
   expressions in one unified stream, preserving exact source spans and normal
   error recovery automatically.
4. **Compact Pratt precedence and explicit disambiguation vs. grammar
   duplication:**
   To work around ANTLR4's left-recursion rules in `Sapphire.g4`, Sapphire had
   to duplicate postfix indexing, calls, and member access across both
   `nonLambdaExpression` and `postfixExpression` (so `clone`, `copy`, and `in`
   bind tightly without ambiguity), hoist `lambdaExpression` outside
   `nonLambdaExpression` for `matchPattern`, and rely on ALL(*) speculative
   lookahead to separate generic calls (`id<int>(x)`) from `<` comparisons and
   struct initializers (`Point { x = 1 }`) from blocks. A Pratt expression
   parser encodes all operator precedence and associativity in one small
   binding-power table, handles `?.`, `??`, `as`, and ternary `? :` without
   duplicated rule layers, and resolves `<T>` and struct literals via explicit,
   bounded lookahead with predictable linear-time behavior.
5. **Zero codegen toolchain overhead and LSP/formatter readiness:**
   Updating `Sapphire.g4` currently requires a JVM and a pinned ANTLR4 JAR
   (checksum-verified in CI) to regenerate checked-in parser files, and
   `antlr4-python3-runtime` adds runtime weight (including in the Pyodide
   browser bundle). A hand-written Rust parser needs zero build-time generators
   or parser-runtime crates, compiles directly to `wasm32-unknown-unknown`, and
   makes it straightforward to preserve comments/trivia and produce partial
   ASTs on incomplete buffers—the exact foundation needed for a future native
   formatter (`sapphire fmt`) or Rust LSP (`sapphire-lsp`).

### ADR-7: Faithful multi-pass semantic pipeline over `salsa`

We evaluated three architectures for `compiler/sapphire-semantics/`:

| Option | Pros | Cons |
| :--- | :--- | :--- |
| **Faithful 6-pass pipeline mirroring `sapphire/semantics/` (chosen)** | Direct 1:1 mapping from battle-tested Python passes; minimizes drift on NLL local borrows, arena escapes, diamond destructors, and `LoweringPlanner`; fastest path to 100% diagnostic and MIR parity; clean modular files (`<= 600` LOC target) | Re-runs whole-module passes on batch compiles unless wrapped in a module cache later |
| **Incremental query database (`salsa`)** | Ideal for sub-millisecond IDE edits on huge multi-hundred-file workspaces | Heavy impedance mismatch against the 6-pass Python oracle; high upfront complexity (interned IDs, cycle recovery, query revisioning) before a Rust LSP is even committed |
| **Clean-sheet Hindley-Milner constraint solver** | Could support broader global type inference later | High risk of unintentional spec divergence (accepting or rejecting programs differently from Python); violates the 100% backwards-compatibility mandate |

* **Decision:** Mirror the existing 6-pass pipeline and immutable
  `SemanticContext` model in `compiler/sapphire-semantics/`.
* **Rationale:** Keeping a 1:1 structural correspondence with
  `sapphire/semantics/` makes differential debugging tractable across ~28.3k
  LOC of semantic rules. If a Rust LSP is built later, module-level caching or
  `salsa` can wrap these clean pass entrypoints without complicating Stage 2.

### ADR-8: Shared `error_codes.json` catalog and diagnostic parity

* **Decision:** Extract the 31 `ErrorCode` definitions from
  `sapphire/common/error_codes.py` into a checked-in `error_codes.json`
  manifest shared by Python and Rust, and gate `sapphire-semantics` on exact
  `{code, severity, line, col}` parity via `tools/diff_frontend.py --stage
  sema` across all negative semantic tests and
  `testing/diagnostics/*.expected` golden snapshots.
* **Rationale:** Maintaining two hand-copied `ErrorCode` enums guarantees
  silent drift whenever a new diagnostic or lint is added. Sharing the manifest
  locks codes and explanations together while verifying exact spans (without
  over-constraining minor human-readable prose improvements outside golden
  snapshots).

### ADR-9: Stage 2 cutover and Python frontend coexistence

* **Decision:** Wire the Rust frontend as the default for `-t native` and
  `-t llvm` once `tools/diff_frontend.py --stage mir` achieves 100%
  byte-identical canonical MIR parity across all 53 E2E fixtures and 75 sample
  files (retaining a `--frontend python` escape hatch for differential
  debugging). Keep `sapphire/` intact in the repository as the scripting
  transpiler, LSP server, Pyodide playground backend, and continuous
  differential oracle.
* **Rationale:** Deleting `sapphire/parser/` and `sapphire/semantics/` right
  after Stage 2 would break `-t python`, `-t lua`, `-t love2d`, the VS Code
  LSP, and the browser playground unless Stage 3, a Rust LSP, and a WASM
  playground all landed simultaneously. Coexistence lets Stage 2 ship native
  compile-speed wins immediately and keeps two independent frontends available
  for differential fuzzing.

### ADR-10: Emit Lua and Python from Typed AST and `SemanticContext`, not MIR

We evaluated two lowering levels for optional Stage 3 (`sapphire-emit-lua` and
`sapphire-emit-py`):

| Option | Pros | Cons |
| :--- | :--- | :--- |
| **Emit from Rust Typed AST + `SemanticContext` (`LoweringPlanner`) (chosen)** | Clean, idiomatic, human-debuggable Lua and Python; preserves every LuaJIT trace invariant (no `FNEW` IIFEs, unboxed non-reassigned `var` containers, specialized `Struct._copy`, `_G._SP_RT` singleton); natural V3 source maps and Love2D `--dev` hot-reload; exact parity with existing transpiler benchmarks | Separate structured codegen from CFG-based `sapphire-frontend-mir` (mitigated by sharing `LoweringPlanner` metadata) |
| **Emit directly from `MirProgram` CFG** | Single lowering path (`Frontend -> MIR -> {LLVM, Lua, Python}`) | Lua 5.1 and Python lack `goto`, forcing `while true` state-machine dispatch loops that destroy LuaJIT trace compilation, bloat output, degrade source maps, and severely regress LuaJIT performance |

* **Decision:** Emit Lua 5.1/LuaJIT/Love2D and Python 3.12+ from the Rust
  Typed AST paired with `SemanticContext` (`LoweringPlanner`) rather than from
  `MirProgram`.
* **Rationale:** Lua 5.1's lack of `goto` and LuaJIT's strict trace-compilation
  requirements make structured AST emission dramatically superior in both
  runtime performance and debuggability. Sharing `LoweringPlanner` across
  `sapphire-frontend-mir`, `sapphire-emit-lua`, and `sapphire-emit-py` keeps
  evaluation order, borrow elision, and drop semantics consistent without
  sacrificing target quality.

## Related documentation

* [mir_design.md](mir_design.md) — Normative MIR specification, pass pipeline,
  native runtime ABI, and ADRs 1–5.
* [native_compiler.md](native_compiler.md) — Staged Python-to-Rust migration
  rationale, five-layer verification pyramid, and measured performance.
* [compiler.md](compiler.md) — Python frontend pipeline, LuaJIT lowering
  invariants, source maps, and benchmark harness.
* [roadmap.md](roadmap.md) — Stage 1 status, Stage 2 plans, and post-0.1
  exploration.
* [SPEC.md](SPEC.md) — Normative Sapphire language specification.
