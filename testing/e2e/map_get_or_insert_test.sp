// Cross-backend E2E tests for lazy and in-place `map.get_or_insert`.

import std.testing;

var g_drop_log: int = 0;

struct Tracked {
  var id: int;
}

impl Tracked {
  var func __del__() {
    g_drop_log = g_drop_log * 10 + self.id;
  }
}

func make_val(var counter: int, val: int): int {
  counter += 1;
  return val;
}

func make_opt(var counter: int, val: int): int? {
  counter += 1;
  return val;
}

@test
func test_lazy_default_not_evaluated_on_cache_hit(): int {
  var calls = 0;
  var counts: [String: int] = {"a": 10};
  let v1 = counts.get_or_insert("a", make_val(calls, 99));
  let v2 = counts.get_or_insert("b", make_val(calls, 25));
  let v3 = counts.get_or_insert("b", make_val(calls, 77));
  // Nested get_or_insert inside default is skipped on outer hit.
  let v4 = counts.get_or_insert(
    "a",
    counts.get_or_insert("c", make_val(calls, 50))
  );
  let v5 = counts.get_or_insert(
    "d",
    counts.get_or_insert("c", make_val(calls, 50))
  );
  let res = v1 + v2 + v3 + v4 + v5 + calls * 1000 + counts.size() * 100;
  testing.assert_eq(res, 2520);
  return res;
}

@test
func test_inplace_nested_grid_and_nll_unfreeze(): int {
  var grid: [int: [int: int]] = {};
  var row1 = grid.get_or_insert(2, {});
  row1[3] = 40;
  row1[5] = 2;
  // NLL unfreezes `grid` after last use of `row1`.
  var row2 = grid.get_or_insert(2, {9: 999});
  row2[3] += 8;
  // Immutable borrow permits reading `grid.size()` while `ro` is live.
  let ro = grid.get_or_insert(2, {});
  let sum = ro[3] + ro[5] + grid.size() * 100;

  var groups: [String: [int]] = {};
  var grp = groups.get_or_insert("xs", []);
  grp.push(7);
  grp.push(8);
  let res = sum + groups["xs"][0] + groups["xs"][1] + grid.size() * 1000;
  testing.assert_eq(res, 1165);
  return res;
}

@test
func test_move_only_raii_borrow_and_conditional_move_drop(): int {
  g_drop_log = 0;
  var after_miss = 0;
  var after_hit = 0;
  var cur_id = 0;
  {
    var handles: [String: Tracked] = {};
    var first = Tracked { id = 1 };
    var h1 = handles.get_or_insert("k", move first);
    h1.id = 4;
    after_miss = g_drop_log;
    {
      var spare = Tracked { id = 7 };
      var h2 = handles.get_or_insert("k", move spare);
      h2.id += 2;
    }
    after_hit = g_drop_log;
    let ro = handles.get_or_insert("k", Tracked { id = 9 });
    cur_id = ro.id;
    handles.get_or_insert("k", Tracked { id = 8 });
  }
  let res = after_miss * 10000 + after_hit * 1000 + cur_id * 100 + g_drop_log;
  testing.assert_eq(res, 7676);
  return res;
}

@test
func test_optional_and_nested_optional_hit_vs_miss(): int {
  var calls = 0;
  var m1: [String: int?] = {};
  let a = m1.get_or_insert("empty", none);
  let b = m1.get_or_insert("empty", make_opt(calls, 42));
  let c = m1.get_or_insert("val", make_opt(calls, 42));

  var m2: [String: int??] = {};
  let inner_none: int? = none;
  let d = m2.get_or_insert("sn", inner_none);
  let e = m2.get_or_insert("sn", make_opt(calls, 99));

  var flags = 0;
  if a == none {
    flags += 1;
  }
  if b == none {
    flags += 1;
  }
  if d != none {
    flags += 1;
  }
  if let inner ?= e {
    flags += 1;
    if inner == none {
      flags += 1;
    }
  }
  let res = calls * 1000 + (c ?? 0) * 10 + flags;
  testing.assert_eq(res, 1425);
  return res;
}

@test
func test_fixed_array_value_isolation_and_optional_chaining(): int {
  var fm: [String: [int; 2]] = {};
  var pair = fm.get_or_insert("p", [10, 20]);
  pair[0] = 99;

  var opt_map: [String: int]? = none;
  var calls = 0;
  let r1 = opt_map?.get_or_insert("x", make_val(calls, 5));
  testing.assert_true(r1 == none);
  opt_map = {"x": 30};
  let r2 = opt_map?.get_or_insert("x", make_val(calls, 5));
  let r3 = opt_map?.get_or_insert("y", make_val(calls, 7));

  let res =
    calls * 100000 + pair[0] * 1000 + fm["p"][0] * 100 + (r2 ?? 0) + (r3 ?? 0);
  testing.assert_eq(res, 200037);
  return res;
}
