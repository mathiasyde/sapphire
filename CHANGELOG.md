# Changelog

All notable changes to Sapphire will be documented in this file.

The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.1] - 2026-12-29

See [docs/releases/v0.2.1.md](docs/releases/v0.2.1.md) for full release notes.

### Added

* **Ownership & local borrow-checker ergonomics**:
  * Consuming `move` parameters (`func take(move x: T)`), consuming optional
    unwraps (`if let x ?= move opt`), and optional ownership extraction
    (`opt.extract()`).
  * Explicit escaping closure capture lists (`[copy x, move y] (args) -> ...`).
  * Non-owning `Ref<T>` borrows in function parameters, branch-aware
    `if`/`else` and `match` NLL unfreezing, local constant-index disjointness,
    and field-path closure capture aliasing checks.
  * Lazy, in-place borrowed `map.get_or_insert(key, default)`.
* **Host interop & full Love2D 11.x bindings**:
  * `@extern trait` opaque host handles and `@extern("module.path")` Lua
    `require` imports.
  * Expanded built-in `lib.love2d.*` bindings covering the full Love2D 11.x API.
* **LSP Rename Symbol & editor responsiveness**:
  * Workspace-wide Rename Symbol (`F2` via `prepareRename` + `rename`) across
    scopes, named arguments, fields, traits, enums, generics, and imports.
  * Debounced `didChange` validation, scoped open-dependent revalidation,
    hardened import caching, early syntax diagnostics, and two-stage SLL→LL
    parsing across the compiler and LSP.
* **Compiler lints, hints, and `--deny-warnings`**:
  * Structured `WarningCode` diagnostics for unused imports, unused variables,
    unnecessary `var`, single-statement optional unwraps (`?.`), allocating
    map `.keys()`/`.values()` iteration, loop string concatenation, and
    non-fatal test preconditions, plus cross-language migration hints and
    `sapphire check --deny-warnings`.
* **Documentation & website**:
  * Stage 2 Rust frontend and Stage 3 emitter design doc
    (`docs/rust_frontend_design.md`), lifetime-annotation-free local borrow
    checker documentation across the spec and comparisons, and expanded
    homepage optionals & `guard` showcase.

### Changed

* **Identifier & type-parameter shadowing forbidden**: Re-declaring an
  identifier or generic type parameter that shadows an enclosing lexical scope
  is now a compile-time error across all backends.
* **Erased traits move-only by default**: Trait-typed values (`Trait`) are now
  move-only by default unless explicitly copied via `copy`.
* **`lib.love2d.LoveEngine` renamed to `lib.love2d.Love`**: Simplified the root
  Love2D host trait name across bindings, samples, docs, and release checks.

### Fixed

* **MIR optional chaining on smart references**: Auto-dereference `Ref<T>?` and
  `SharedRef<T>?` receivers during optional field (`?.field`) and method
  (`?.method(...)`) chaining in MIR lowering for full Python/Lua/Native parity.
* **Lua match-arm codegen**: Fixed Lua code generation for expression-bodied
  `match` arms in statement position.
* **Unused-variable lint on type aliases**: Tracked type-position references
  to type aliases so referenced aliases no longer emit false-positive
  `W_UNUSED_VARIABLE` warnings.
* **Sample, doc, and release-workflow hygiene**: Fixed stale `LoveEngine`
  reference in `.github/workflows/release.yml` wheel smoke test and resolved
  all compiler warnings across `samples/`, `README.md`, docs, and website
  snippets.

## [0.2.0] - 2026-12-26

See [docs/releases/v0.2.0.md](docs/releases/v0.2.0.md) for full release notes.

### Added

* **Stage 1 Rust/LLVM 18 native AOT backend (`-t native`, `-t llvm`)**:
  * Versioned Sapphire MIR (`sapphire/mir/`, `compiler/sapphire-mir`) with dual
    Python/Rust verifiers, canonical printer round-trips, and
    `sapphire dump-mir [--json]`.
  * `#![forbid(unsafe_code)]` Rust MIR passes (`drop_elaboration`,
    `trait_lowering`, `coroutine_transform`, `mir_simplify`), textual LLVM 18 IR
    emitter (`sapphire-llvm`), and `sapphire-native` CLI linking via `clang`
    (`-O0` default, `-O2` with `--release`).
  * Miri-verified C-ABI runtime static library (`libsapphire_runtime.a`) backing
    `SpString`, CoW `SpArray`/`SpMap`, closures, `Ref<T>`/`SharedRef<T>`/
    `WeakRef<T>`, bump-allocated `SpArena` + CoW `SpProto`, fail-fast panics,
    and cross-backend `std.*` (`math`, `fs`, `os`, `time`, `utf8`, `testing`).
  * Unified CLI integration (`sapphire run/build -t native [--release]`,
    `sapphire build -t llvm`, `sapphire test -t native [--release]`, and
    native `--dev` watch/rebuild) plus prebuilt release toolchains for
    `linux-x86_64` and `macos-arm64`.
* **3D software ray tracer showcase (`samples/ray_tracer/`)**: Zero-dependency
  5-module ray tracer exercising unboxed structs, closed-world `[Hittable]`/
  `[Material]` traits, and RAII with byte-for-byte identical PPM output across
  Python, Lua 5.1, LuaJIT, and Native `-O2` (21.2x faster than LuaJIT at
  `160x90 @ 4 spp`).
* **Verification, coverage, and release hardening**: Direct LLVM IR
  verification (`sapphire-native verify-ir` / `SAPPHIRE_VERIFY_LLVM_IR=1`),
  `-O2` IR optimization regression checks, `TargetDataLayout` + `offset_of!`
  C-ABI layout locks, Linux ARM64 CI/release verification, blocking Miri and
  ASan+UBSan+MSan gates, 19-feature-family differential fuzzer (+ 200-case
  nightly workflow), E2E-merged Rust coverage floors (`>=83%` workspace /
  `>=90%` runtime), SHA-pinned GitHub Actions, SHA-256 ANTLR verification,
  SRI-pinned web playground assets, and `workflow_dispatch` `dry_run` release
  rehearsals.

### Changed

* **`float` map keys disallowed**: Static type checking and generics now
  enforce `String | int | enum` map keys across all backends to avoid IEEE-754
  `NaN`/`-0.0` hash/equality inconsistencies.
* **Static module-global vs. `var` parameter exclusivity**: Passing a
  module-level `var` global to a function that reads or mutates the same global
  is now rejected statically across all backends.
* **Legacy `sapphire-lang[llvm]` PyPI extra removed**: Dropped the optional
  `llvmlite` extra from `pyproject.toml` now that the Rust/LLVM 18 backend
  ships via `-t native` and `-t llvm`.

### Fixed

* **Deterministic container-element RAII teardown**: Owned collections holding
  RAII structs now invoke element `__del__` destructors deterministically on
  scope exit, reassignment, `clear()`, and element replacement across Python,
  Lua, and Native.
* **Structural value equality on plain structs and traits**: Value structs,
  optionals, nested containers, IEEE-754 `NaN`, and closed-world trait unions
  now compare structurally across all three backends instead of falling back to
  host object identity.
* **Explicit `copy` on optional RAII/custom-copy and `Ref<T>` values**: Fixed
  Python and Lua transpilers to preserve deep `copy` semantics for optional
  RAII/custom-copy structs and `Ref<T>` values, matching Native parity.
* **Cross-backend `std.testing` & Lua range parity**: Native `expect_*`
  assertions now accumulate failures per test case like Python and Lua, and Lua
  `range(..., step = 0)` now panics consistently with Python and Native.
* **7-phase audit remediation & MIR/runtime hardening**: Hardened
  `sapphire-native` CLI/header sanitization, fixed runtime overflow/UTF-8/map
  deep-copy alignment/re-entrancy/sort-by RAII edge cases, hoisted non-entry
  allocas and removed unsound `noalias` attributes in `sapphire-llvm`, fixed
  MIR pass edge cases and added verifier/printer DoS guards, and fixed
  `lib.love2d` MIR validation (`@extern` deduplication, static `TraitMethod`
  arity, optional empty literals).

## [0.1.1] - 2026-12-17

See [docs/releases/v0.1.1.md](docs/releases/v0.1.1.md) for full release notes.

### Fixed

* **Love2D 11.x crash-screen demangler**: Hook `love.errorhandler or
  love.errhand` (since Love2D 11.x leaves `love.errorhandler` `nil` by
  default), normalize `@`-prefixed chunk names in `_G._SP_LINE_MAPS` so
  hot-reloads refresh line maps in place, avoid mis-attributing
  `_sapphire_runtime.lua` or engine frames, and render a concise Sapphire error
  summary without duplicating Love2D's raw Lua traceback.
* **`--dev` live hot-reloading**:
  * Resolve symlinked output paths (such as macOS `/tmp` -> `/private/tmp`)
    when writing `.sapphire_reload`.
  * Re-evaluate top-level `let` constants on reload while preserving both
    initialized and uninitialized top-level `var` state.
  * Persist `_SP_DEV_WATCHER` state on `_G`, deduplicate single-tick reloads,
    and reload modified dependency modules before `main.lua` while patching
    cached `_sp_mod_` export tables in place.
  * Gate `@on_reload` hooks so they run only on subsequent reloads rather than
    on initial module load.
* **macOS test portability**: Normalize temporary directory assertions across
  CLI, LSP, and semantics tests using `realpath` / `Path.resolve()`.

## [0.1.0] - 2026-12-16

See [docs/releases/v0.1.0.md](docs/releases/v0.1.0.md) for the full initial
release announcement.

### Added

#### Language core and type safety
* Static type system with scalar primitives (`int`, `float`, `bool`, `none`,
  `void`), UTF-8 `String` with f-string interpolation, `Range`, homogeneous
  arrays (`[T]`, `[T; N]`), and typed maps (`[K: V]`).
* Explicit optionals (`T?`), optional chaining (`?.`), nil-coalescing (`??`),
  conditional unwrapping (`if let ?=`, `if var ?=`), multi-binding `if`
  headers, and Swift-style `guard ... else` statements with scope promotion.
* Exhaustive value-producing and statement-mode `match` expressions with
  multi-pattern arms and explicit `yield` blocks.
* Integer- and string-backed nominal `enum` types with static `as` casts and
  fallible `.from(...)` parsing.
* Named arguments, default parameter values, multiple return destructuring,
  ternary expressions, first-class functions, and lambdas with bidirectional
  parameter type inference.

#### Code reuse, modules, and generics
* Multi-parent static structural delegation (`struct Child: Parent1, Parent2`)
  with constructor chaining, qualified ancestor dispatch, and prohibited
  up-casting (`Child as Parent`).
* Zero-vtable `trait` contracts with default method bodies, transitive
  inheritance across delegated structs, partial child overrides, and
  multi-parent conflict checks.
* Opt-in, arena-managed, data-only prototypal state delegation (`proto` /
  `clone`) with live delegation, local shadowing, and lazy Copy-on-Write (CoW)
  isolation on nested reference writes.
* Compile-time monomorphized generics (`<T, U>`) for structs, traits, `impl`
  blocks, and functions with call-site type inference.
* Private-by-default modules with explicit `export { ... }` manifests,
  compile-time constant evaluation (`let`, `static let`), and
  construction-contract field encapsulation via `__init__`.

#### Memory safety, ownership, and coroutines
* Scope-bound exclusivity without lifetime annotations: const-ref by default,
  explicit `var` parameters and `var func` methods, zero-copy NLL-checked
  scoped local borrows (`let`/`var b = a;`) for structs and dynamic
  collections, and call-site reference exclusivity (including subscript
  projections, prototype lineages, `for-in` collection freezes, and global
  reentrancy checks).
* Uniform primitive-copy, implicit owning-sink moves, explicit `copy`, and
  deterministic LIFO RAII: regular `struct`s are never implicitly copied on
  assignment; owned non-RAII locals implicitly move into owning sinks;
  independent duplicates use explicit `copy <expr>` (with optional `func
  __copy__()` hook); and RAII destructors (`__del__`) enforce move-only
  ownership (`move x`), compile-time use-after-move checks, and
  conditional-move drop flags.
* Lexical `Arena()` scopes (`in <arena>`) with LIFO teardown, scope/LIFO escape
  analysis, cross-arena clone checks, and generation invalidation.
* Smart heap references (`Ref<T>`, deeply immutable `SharedRef<T>`, and
  `WeakRef<T>`) with static heap self-containment checks.
* First-class stackless `Coroutine<T>` generators and sequencers (`.step()`,
  `.is_done()`, `.reset()`) with borrow-escape and suspension-point RAII checks.

#### Backends, host interop, and tooling
* Multi-target compiler pipeline (ANTLR4 grammar, AST builder, semantic
  analyzer, borrow/arena/escape checkers, static lints, and target registry).
* Production Python and Lua 5.1/LuaJIT transpilers with cross-backend parity
  tests, `@extern`/`@export` host interop, Source Map v3 (`.lua.map`), runtime
  stack-trace demangling (including Love2D crash overlay), and `--dev` live
  hot-reloading with `@on_reload` hooks.
* Experimental LLVM IR prototype (`sapphire-lang[llvm]`, opt-in Python API
  import, not exposed via CLI `-t`) for primitives, functions, stack locals,
  arithmetic, and basic structs.
* Cross-backend standard library (`sapphire/lib/std/`) and Love2D host bindings
  (`sapphire/lib/love2d/`).
* Unified `sapphire` CLI (`run`, `build`, `check`, `test`, `explain`, `lsp`,
  `parse`, `dump-ast`, `--version`) with `--json` diagnostics and built-in
  `@test` runner (`std.testing`, including unwrapping `assert_not_none`, `fail`,
  and equality-assertion lint warnings).
* Language Server Protocol (LSP) server (`sapphire/lsp/`, including quick-fix
  code actions) and VS Code extension (`tools/vscode-extension/`).
* Documentation site (`docs/`, `web/`), core design guide, native backend
  roadmap, language comparisons, and interactive browser playground.
