// End-to-end tests for escaping closure explicit capture lists
// (`[move p, copy q] (x: int) -> ...`).

import std.testing;

// Plain copyable value struct captured by move and by copy.
struct Config {
  var scale: int;
  var bias: int;
}

// Value struct with a custom `__copy__()` hook to verify deep-copy invocation.
struct CustomVal {
  var val: int;
  var copies: int = 0;
}

impl CustomVal {
  func __copy__(): CustomVal {
    return CustomVal { val = self.val, copies = self.copies + 1 };
  }
}

// Factory returning an escaping closure owning moved struct and array values.
func make_scorer(scale: int, bias: int): (int) -> int {
  let cfg = Config { scale = scale, bias = bias };
  let weights = [2, 5, 8];
  return [move cfg, move weights] (idx: int) -> int {
    return cfg.scale * weights[idx] + cfg.bias;
  };
}

// Factory capturing snapshots from borrowed `var` and const-ref parameters.
func make_param_snapshot(var base: int, item: CustomVal): () -> int {
  let cb = [copy base, copy item] () -> base + item.val + item.copies * 100;
  base = base + 50;
  return cb;
}

// Verifies `[move ...]` closures own moved structs/arrays across return.
@test
func test_escaping_move_struct_and_array(): int {
  let scorer = make_scorer(3, 1);
  let a = scorer(0);
  let b = scorer(1);
  let c = scorer(2);
  testing.assert_eq(a, 7);
  testing.assert_eq(b, 16);
  testing.assert_eq(c, 25);
  return a + b + c;
}

// Verifies `[copy ...]` snapshots `var` primitives, strings, and containers.
@test
func test_escaping_copy_snapshot_isolates_mutations(): int {
  var count = 10;
  var label = "hi";
  var data = [1, 2, 3];
  let snap = [copy count, copy label, copy data] () -> (
    count + label.size() + data.size()
  );
  count = 999;
  label = "changed";
  data.push(4);
  let snap_val = snap();
  testing.assert_eq(snap_val, 15);
  testing.assert_eq(count, 999);
  testing.assert_eq(data.size(), 4);
  return snap_val * 100 + data.size();
}

// Verifies `[copy i]` snapshots distinct loop-variable values per iteration.
@test
func test_loop_var_snapshot_captures(): int {
  var cbs: [(int) -> int] = [];
  var i = 0;
  while i < 4 {
    cbs.push([copy i] (delta: int) -> i * 10 + delta);
    i = i + 1;
  }
  let total = cbs[0](1) + cbs[1](2) + cbs[2](3) + cbs[3](4);
  testing.assert_eq(total, 70);
  return total;
}

// Verifies `[copy s]`/`[move s]` with `SharedRef<T>` and implicit `let String`.
@test
func test_shared_ref_copy_and_move_captures_and_let_string(): int {
  let prefix = "ok";
  var shared = SharedRef(Config { scale = 3, bias = 4 });
  let cb1 = [copy shared] () -> shared.scale * 10 + prefix.size();
  let cb2 = [move shared] () -> shared.bias * 10 + prefix.size();
  let v1 = cb1();
  let v2 = cb2();
  testing.assert_eq(v1, 32);
  testing.assert_eq(v2, 42);
  return v1 * 100 + v2;
}

// Verifies `[copy]` from borrowed `var` params and custom `__copy__()` hooks.
@test
func test_copy_from_borrowed_var_param_and_custom_copy_hook(): int {
  var x = 7;
  let orig = CustomVal { val = 20, copies = 0 };
  let cb = make_param_snapshot(x, orig);
  testing.assert_eq(x, 57);
  let res = cb();
  testing.assert_eq(res, 127);
  return res * 100 + x;
}
