# Sapphire vs. C++

This document compares Sapphire's architecture and language design with
**C++**, focusing on memory safety, resource management, object models, and
compilation ergonomics.

## 1. Overview and motivation

C++ demonstrates that deterministic resource management (RAII) and zero-cost
abstractions can achieve high performance without garbage collection. However,
backward compatibility with C and legacy constructs introduce common sources
of complexity:

1. **Memory safety risks**: Null pointer dereferences, use-after-free,
   dangling references, buffer overruns, and unrestricted pointer aliasing.
2. **Object-oriented complexity**: Object slicing on value assignments, virtual
   method table (vtable) cache overhead, and multiple-inheritance ambiguities.
3. **Control flow and compilation friction**: Stack-unwinding exceptions
   (`try`/`catch`/`throw`), textual `#include` cascades, and preprocessor
   macro collisions.

Sapphire retains deterministic systems execution while addressing these
vulnerabilities at compile time:
* **Null safety and bounds checking**: Optionals (`T?`), safe pattern
  matching, and bounds-checked collections prevent null-dereference crashes
  and undefined behavior.
* **Syntactic delegation & zero-vtable polymorphism**: Struct inheritance is
  treated as compile-time composition and forwarding, while heterogeneous
  trait collections are verified statically (erased in the Python/Lua
  transpilers and lowered to closed tagged unions in the Stage 1 native LLVM
  backend).
* **Deterministic, exception-free resource management**: RAII destructors
  (`__del__()`) and lexical block scopes guarantee deterministic LIFO teardown
  without stack unwinding.

## 2. Detailed pain-point analysis

### 2.1 Null pointers, manual memory management, and undefined behavior

* **The C++ pain point**:
  Raw pointers in C++ (`T*`) can be null, uninitialized, or pointed to invalid
  memory. Dereferencing `nullptr`, arithmetic overstepping bounds, or using
  memory after freeing (`free` / `delete`) results in undefined behavior or
  memory corruption. Modern C++ introduces smart pointers (`std::unique_ptr`,
  `std::shared_ptr`), but raw pointers, unchecked array indexing (`arr[i]`),
  and iterator invalidation remain pervasive.
* **Sapphire's solution**:
  1. **Complete elimination of null pointers**: Sapphire has no `nullptr` or
     raw pointer types. Empty states are represented exclusively through
     first-class optionals (`T?`) and the `none` keyword
     ([docs/SPEC.md (Optionals & Null Safety)](SPEC.md#optionals-and-null-safety)).
  2. **Compile-time safe unwrapping**: Optionals must be unwrapped safely
     using conditional unwrapping (`if let x ?= opt`), Swift-style guard
     statements (`guard let x ?= opt else { ... }`), or nil-coalescing
     fallbacks (`opt ?? default_val`).
  3. **Safe & checked access**: Dynamic array indexing performs runtime bounds
     checking, and collections provide safe optional lookups
     (`array.get(idx)`, `map.get(key)`) that return `none` on out-of-bounds
     access rather than triggering undefined behavior
     ([docs/SPEC.md (Collection Access & Indexing)](SPEC.md#collection-access-and-indexing)).
  4. **Const-reference by default**: Non-primitive types are passed by
     constant reference by default without raw pointer syntax or manual
     address-of operators (`&`)
     ([docs/SPEC.md (Variable Bindings)](SPEC.md#variable-bindings-let-and-var)).

### 2.2 Object slicing and inheritance hierarchies

* **The C++ pain point**:
  In C++, assigning a derived class instance to a base class variable by value
  silently slices off the derived instance's data members. Furthermore, class
  hierarchies suffer from multiple-inheritance ambiguities (the "diamond
  problem"), virtual base classes, and confusion between static non-virtual
  shadowing and dynamic overriding.
* **Sapphire's solution**:
  1. **Strict prohibition of struct up-casting**: Sapphire strictly forbids
     casting or passing child structs as parent struct types (e.g., `cat as
     Animal` produces a compile-time error)
     ([docs/SPEC.md (Prohibited Conversions)](SPEC.md#prohibited-conversions-with-the-as-operator) & [Disallowed Up-Casting](SPEC.md#disallowed-up-casting)). Object slicing is eliminated
     by construction.
  2. **Syntactic delegation (composition + forwarding)**: Inheritance syntax
     (`struct Child: Parent1, Parent2`) is treated strictly as **compile-time
     syntactic delegation**
     ([docs/SPEC.md (Syntactic Delegation)](SPEC.md#syntactic-delegation-transparent-forwarding)).
     The compiler inlines parent layouts into nested composition and
     auto-generates forwarding methods, eliminating virtual inheritance
     complexities while maintaining ergonomic syntax.
  3. **Strict separation of data and behavior**: Data layouts (`struct`) and
     method implementations (`impl`) are strictly segregated
     ([docs/SPEC.md (Structs & Implementation Blocks)](SPEC.md#structs-and-implementation-blocks)),
     preventing accidental field hiding or layout corruption.

### 2.3 Virtual method tables (vtables) and dynamic dispatch penalties

* **The C++ pain point**:
  Polymorphism in C++ relies on virtual functions and compiler-generated
  vtables. Every virtual method call incurs an indirect pointer dereference
  (`this -> vptr -> vtable -> func`), causing CPU instruction-cache misses and
  preventing the compiler from performing function inlining and interprocedural
  optimizations.
* **Sapphire's solution**:
  1. **Zero-vtable default architecture**: Sapphire eliminates virtual
     method tables from standard application code, struct inheritance, and
     `[Trait]` collections ([docs/SPEC.md (Minimizing Vtables)](SPEC.md#isolating-and-minimizing-virtual-method-tables-vtables)).
  2. **Compile-time monomorphization**: Parametric polymorphism (generics) and
     trait implementations are monomorphized into specialized static functions
     with direct jump instructions and full inlining opportunities
     ([docs/SPEC.md (Generics & Parametric Polymorphism)](SPEC.md#generics-and-parametric-polymorphism)).
  3. **Tagged-union heterogeneous collections**: Heterogeneous collections
     typed by traits (e.g. `[Renderable]`) do not use fat pointers or vtables.
     In the Python/Lua transpilers, traits are verified statically and erased;
     the Stage 1 native LLVM backend synthesizes internal closed tagged unions
     with contiguous memory layouts and inlinable branch/jump tables
     ([docs/SPEC.md (Traits)](SPEC.md#traits-compile-time-contracts-and-implicit-subtyping)).
  4. **Data-only prototypal inheritance**: Dynamic prototypal delegation
     (`proto` / `clone`) delegates and shadows state only; methods remain
     statically dispatched based on concrete types
     ([docs/SPEC.md (Prototypal State Delegation)](SPEC.md#prototypal-state-delegation-proto-and-clone)).

### 2.4 Exception safety and stack unwinding overhead

* **The C++ pain point**:
  C++ exceptions (`throw`, `try`, `catch`) introduce non-local control flow,
  complicating code reasoning and requiring intricate guarantees (basic,
  strong, or no-throw). Exception handling requires runtime stack-unwinding
  tables, increases binary size, and triggers process termination
  (`std::terminate`) if an exception escapes during stack unwinding inside a
  destructor.
* **Sapphire's solution**:
  1. **No throwable exceptions**: Sapphire completely omits
     `throw`/`try`/`catch` language machinery
     ([docs/SPEC.md (Avoiding Throwable Exceptions)](SPEC.md#avoiding-throwable-exceptions)).
  2. **Explicit, typed fallibility**: Functions express failure explicitly in
     their signatures using optional return types (`T?`), multiple return
     values (`T, bool`), or exhaustive `match` expressions
     ([docs/SPEC.md (Match Expressions)](SPEC.md#match-expressions) & [Functions](SPEC.md#functions-closures-and-coroutines)). Callers must acknowledge error
     paths explicitly.
  3. **Deterministic scope teardown**: Struct destructors (`func __del__()`)
     guarantee deterministic LIFO teardown on scope exit, early `return`, or
     loop control jumps (`break`/`continue`) without exception machinery
     ([docs/SPEC.md (Deterministic Destructors)](SPEC.md#deterministic-destructors-__del__)).

### 2.5 Header files, compilation cascades, and preprocessor macros

* **The C++ pain point**:
  C++ relies on textual `#include` directives inherited from C. Header files
  repeatedly parse redundant declarations across translation units,
  necessitating header guards (`#ifndef` / `#pragma once`), forward
  declarations, and private implementation idioms (`PImpl`). Additionally, the
  unhygienic C preprocessor (`#define`) pollutes global scopes and causes
  subtle macro collisions.
* **Sapphire's solution**:
  1. **First-class module system**: Modules are declared directly via file
     hierarchy and imported using clean dot-syntax (`import std.math;`)
     ([docs/SPEC.md (Module Imports)](SPEC.md#module-imports-import)). Textual inclusion
     is eliminated.
  2. **Private by default with explicit export manifests**: All top-level
     declarations are module-private by default. Public interfaces are declared
     in a single, unambiguous `export { ... }` block per file
     ([docs/SPEC.md (Export Manifest)](SPEC.md#explicit-export-manifest-export)).
  3. **No preprocessor**: Constants use compile-time evaluated `let` and
     `static let` bindings (conventionally named in `SCREAMING_SNAKE_CASE`);
     code generation is handled by compile-time generics and AST
     monomorphization rather than macro token substitution.

### 2.6 Pointer aliasing and local borrow checking

* **The C++ pain point**:
  Because C++ allows first-class pointers and mutable references (`T&`) to bind
  to the same memory location without static lifetime or aliasing checks,
  mutations through one reference can silently invalidate or corrupt data read
  through another reference in the same function call. Compilers must assume
  pointers might alias, restricting optimization.
* **Sapphire's solution**:
  1. **Lifetime-annotation-free local borrow checker**: Sapphire deliberately
     omits first-class reference types (`T&`) and enforces a second-class
     **local borrow checker**—combining compile-time **call-site exclusivity**
     (a path cannot be passed mutably as `var` if an overlapping path is also
     borrowed in that call) with NLL local borrows that freeze parent bindings
     until last use
     ([docs/SPEC.md (Local Borrow Checking and Call-Site Exclusivity)](SPEC.md#local-borrow-checking-and-call-site-exclusivity)).
  2. **Const by default**: Variable bindings are immutable constants (`let`)
     by default. Mutation requires explicit `var` declarations, and
     non-static methods cannot mutate `self` unless explicitly declared with
     `var func` ([docs/SPEC.md (Variable Bindings)](SPEC.md#variable-bindings-let-and-var)
     & [Structs & Implementation Blocks](SPEC.md#structs-and-implementation-blocks)).
  3. **Copy-on-Write (CoW) mutation safety**: In prototypal delegation,
     mutating a nested reference field inside a cloned object automatically
     triggers recursive path-copying Copy-on-Write (CoW), lazily copying each
     shared link along the mutated path to isolate the clone from the
     prototype
     ([docs/SPEC.md (Prototypal State Delegation)](SPEC.md#prototypal-state-delegation-proto-and-clone)).

### 2.7 Dangling references, escapes, and lifetime bugs

* **The C++ pain point**:
  Returning a reference or pointer to a stack-allocated variable from a
  function is a classic C++ bug causing immediate use-after-free. Storing raw
  pointers or `std::string_view` references to short-lived objects in
  long-lived data structures causes silent memory corruption.
* **Sapphire's solution**:
  1. **By-value returns with RVO**: Returning local stack structs is always
     performed by value, with Return-Value Optimization (RVO) copy elision
     constructing instances directly in the caller's stack frame in the Stage 1
     native LLVM backend
     ([docs/SPEC.md (Variable Bindings)](SPEC.md#variable-bindings-let-and-var)
     & [Memory Architecture](SPEC.md#memory-architecture-arenas-and-smart-references)).
  2. **Second-class borrows (no storable or returnable references)**: Because
     Sapphire omits first-class reference types, returning borrows to local
     stack frames or storing them in structs and collections is statically
     impossible
     ([docs/SPEC.md (Omitting First-Class References)](SPEC.md#omitting-first-class-references-in-favor-of-a-second-class-borrow-checker)).
  3. **Lexical arenas and smart heap references**: Dynamic prototypes reside
     in explicit `Arena`s with static escape analysis prohibiting inner-arena
     references from escaping to outer scopes or function returns, while
     `Ref<T>`, deeply immutable `SharedRef<T>`, and `WeakRef<T>` provide
     explicit heap ownership when values must outlive a lexical scope
     ([docs/SPEC.md (Memory Architecture)](SPEC.md#memory-architecture-arenas-and-smart-references)).

## 3. Explicit trade-offs: what Sapphire gives up vs. C++

To eliminate C++'s pitfalls and complexity without introducing a garbage
collector or lifetime syntax, Sapphire makes deliberate engineering
concessions:

| Dimension | C++ | Sapphire | Rationale / concession in Sapphire |
| :--- | :--- | :--- | :--- |
| **First-class references & views** | Arbitrary `T&`, `const T&`, `std::span<T>`, and `std::string_view` in structs and returns (unchecked). | Second-class local borrow checker (borrows only in params, NLL locals, unwraps, and non-escaping closures/coroutines). | **Trade-off:** Custom containers cannot return zero-copy interior `T&` getters or borrowed sub-slices. In exchange, dangling references and iterator invalidation are eliminated with zero `'a` lifetime annotations. |
| **Heap memory deallocation granularity** | Fine-grained, per-object heap deallocation (`delete`, `free`, `std::unique_ptr`). | Stack-first allocation + bulk lexical teardown in `Arena`s, plus explicit `Ref<T>` (unique heap ownership freed on drop) and deeply immutable `SharedRef<T>` / `WeakRef<T>`. | **Trade-off:** Individual objects inside an `Arena` cannot be freed independently prior to whole-arena teardown, and `SharedRef<T>` disallows interior mutation. In exchange, manual memory management and use-after-free bugs are eliminated. |
| **Open vs. closed polymorphism** | Open dynamic polymorphism via vtables (dynamic shared libraries can introduce new subclasses without recompiling existing code). | Closed-world `trait` contracts and compile-time monomorphization by default (zero implicit vtables). | **Trade-off:** Trait collections require visibility of implementors to avoid vtable overhead. In exchange, implicit vtable headers and indirect dispatch are eliminated. |
| **Move semantics & ownership transfers** | Explicit rvalue references (`&&`), move constructors, and `std::move`. | Implicit owning-sink moves for owned non-RAII locals, explicit `move x` for move-only RAII resources, zero-copy NLL local borrows, and explicit `copy x` for independent duplicates. | **Trade-off:** Eliminates C++ value-category complexity (prvalues, xvalues, lvalues) and custom move constructors while still transferring large structs and RAII resources with zero copying and compile-time use-after-move checks. |
| **Encapsulation granularity** | Fine-grained member access specifiers (`public`, `protected`, `private`, `friend`). | Module-level `export { ... }` manifests plus construction-contract encapsulation via `__init__` (publicly readable, module-write-only fields). | **Trade-off:** Struct fields remain readable externally and writable anywhere inside their defining module. In exchange, syntax remains uncluttered and boilerplate getters disappear. |
| **Low-level unrestricted manipulation** | Arbitrary pointer arithmetic, reinterpret casts, union punning, inline assembly. | Infallible static casting (`as`), safe optionals, and strong type safety. | **Trade-off:** Low-level bit twiddling and raw memory overlays are constrained. In exchange, undefined behavior and raw pointer corruption are eliminated by the type system. |
| **Toolchain & native target** | Decades of compiler maturity (GCC, Clang, MSVC) with native optimization passes. | Transpiles to Python and Lua and compiles standalone native binaries via its Stage 1 Rust/LLVM 18 backend (`-t native` / `-t llvm`); Stage 2 pure-Rust frontend and DWARF debug info remain on the roadmap. | **Trade-off:** Sapphire's native backend is younger than GCC/Clang/MSVC, trading ecosystem maturity for shared scripting-host and native parity. |

## 4. Feature-by-feature comparison matrix

| Feature | C++ | Sapphire | Sapphire advantage / difference |
| :--- | :--- | :--- | :--- |
| **Null safety** | Nullable pointers (`nullptr`), unchecked dereferences | Explicit optionals (`T?`), `none`, safe unwrapping (`?=`, `??`, `guard`) | Compile-time null safety; zero null-dereference crashes |
| **Memory model** | Manual heap/stack, smart pointers, raw pointer arithmetic | Stack-first default; lexical `Arena`s for `proto`s; explicit `Ref<T>` and `SharedRef<T>` / `WeakRef<T>` | Deterministic memory without manual pointer tracking or leaks |
| **Passing semantics** | By value by default; explicit `&`, `const&`, `&&` | Passed by constant reference by default; explicit `var` for mutation | Clean signatures without pointer/reference punctuation |
| **Structural reuse** | Physical class inheritance (multiple, virtual) | Syntactic delegation (`struct Child: Parent`) with auto-forwarding | Zero-vtable code reuse; eliminates forwarding boilerplate |
| **Up-casting** | Permitted; risk of object slicing or dispatch bugs | Strictly prohibited (`Child as Parent` rejected) | Prevents object slicing and method-dispatch ambiguities |
| **Dynamic dispatch** | Dynamic dispatch via vtables and `vptr` headers | Compile-time verified `trait` contracts (zero implicit vtables) | Eliminates implicit vtable overhead in application code |
| **Dynamic state modification** | Hardcoded struct layouts; requires runtime maps/variants | Opt-in prototypal delegation (`proto`, `clone`, CoW) | Rapid dynamic state prototyping without losing static dispatch |
| **Aliasing & borrow safety** | Unchecked first-class `T&` and pointer aliasing; potential UB | Lifetime-annotation-free local borrow checker (NLL borrows + call-site exclusivity) | Eliminates overlapping mutable aliasing and dangling references statically |
| **Error handling** | Unwinding exceptions (`throw`/`try`/`catch`) | Optionals (`T?`), multiple return values, pattern matching (`match`) | No hidden control flow jumps or stack-unwinding runtime cost |
| **Resource management** | RAII via destructors; manual exception guards | RAII via `__del__()` (with native RVO elision) and lexical block scopes | Deterministic LIFO teardown without exception overhead |
| **Compilation unit** | Textual `#include` headers, preprocessor macros | Modular `import` paths with explicit `export` manifests | Fast compilation; zero namespace pollution or header guards |
| **Development loops** | Slow recompilation and link cycles; external hot-reload hooks | Live hot-reloading (`--dev`) with in-place struct and prototype method patching | Instant iteration without losing runtime application state |
| **API ergonomics** | Positional arguments, complex overload resolution | Named parameters (`arg = val`), default parameter values, f-strings | Self-documenting call sites and expressive string formatting |
| **Coroutines** | Complex C++20 coroutine machinery (`co_await`, `promise_type`) | First-class `Coroutine<T>` with simple `yield` and `.step()` API | Ergonomic frame sequencing and streaming generators |
