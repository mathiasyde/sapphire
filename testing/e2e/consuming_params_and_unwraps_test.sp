// End-to-end tests for consuming `move` / `move var` parameters and consuming
// optional unwraps (`if let/var x ?= move opt`, `guard var x ?= opt.extract()`).

import std.testing;

var drop_log: [int] = [];

// Binary tree node built via consuming `move` parameters with `= none` defaults.
struct TreeNode {
  let val: int;
  var left: Ref<TreeNode>?;
  var right: Ref<TreeNode>?;
}

// Consuming constructor helper using optional `move` parameters.
func make_node(
  val: int,
  move left: Ref<TreeNode>? = none,
  move right: Ref<TreeNode>? = none
): Ref<TreeNode> {
  return Ref(TreeNode { val = val, left = move left, right = move right });
}

// Recursively sums all values in a binary tree.
func sum_tree(node: Ref<TreeNode>?): int {
  if let cur ?= node {
    return cur.val + sum_tree(cur.left) + sum_tree(cur.right);
  }
  return 0;
}

// RAII handle that records its `id` when destroyed.
struct Tracked {
  let id: int;
}

impl Tracked {
  func __del__() {
    drop_log.push(self.id);
  }
}

// Mutable RAII handle that records its final `value` when destroyed.
struct Boxed {
  var value: int;
}

impl Boxed {
  func __del__() {
    drop_log.push(self.value);
  }
}

// Consumes `item` and drops it at function exit.
func drop_in_callee(move item: Tracked): int {
  return item.id;
}

// Consumes `item` and drops it on early return as well as normal exit.
func early_return_drops(move item: Tracked, take_early: bool): int {
  if take_early {
    return item.id * 10;
  }
  return item.id;
}

// Transfers ownership of a consuming parameter back to the caller.
func pass_through(move item: Tracked): Tracked {
  return move item;
}

// Mutates a `move var` parameter and moves it into a caller-owned array.
func bump_and_store(move var item: Boxed, var out: [Boxed]) {
  item.value = item.value + 5;
  out.push(move item);
}

// Mutates a `move var` parameter, overwrites it, and lets callee drop both.
func bump_and_replace(move var item: Boxed): int {
  item.value = item.value + 5;
  item = Boxed { value = 99 };
  return item.value;
}

// Singly linked stack node for `guard var head ?= self.head.extract()`.
struct StackNode {
  var val: int;
  var next: Ref<StackNode>?;
}

// Owned singly linked stack using `.extract()` + consuming unwraps.
struct Stack {
  var head: Ref<StackNode>? = none;
}

impl Stack {
  var func push(val: int) {
    let old = self.head.extract();
    self.head = Ref(StackNode { val = val, next = move old });
  }
}

// Verifies consuming `move` parameters with fresh rvalue defaults and moves.
@test
func test_consuming_tree_builder_with_default_none(): int {
  let left_sub = make_node(2, make_node(1));
  let root = make_node(10, move left_sub, make_node(3));
  let s1 = sum_tree(root);
  let right_only = make_node(20, right = make_node(5));
  let s2 = sum_tree(right_only);
  testing.assert_eq(s1, 16);
  testing.assert_eq(s2, 25);
  return s1 * 100 + s2;
}

// Verifies callee-owned RAII drops on normal exit, early return, and RVO move.
@test
func test_consuming_param_raii_drop_and_early_return(): int {
  drop_log = [];
  let a = Tracked { id = 1 };
  let r1 = drop_in_callee(move a);
  testing.assert_eq(drop_log.size(), 1);
  testing.assert_eq(drop_log[0], 1);

  let b = Tracked { id = 2 };
  let r2 = early_return_drops(move b, true);
  testing.assert_eq(drop_log.size(), 2);
  testing.assert_eq(drop_log[1], 2);

  let c = Tracked { id = 3 };
  let c2 = pass_through(move c);
  testing.assert_eq(drop_log.size(), 2);
  let r3 = drop_in_callee(move c2);
  testing.assert_eq(drop_log.size(), 3);
  testing.assert_eq(drop_log[2], 3);
  return r1 + r2 + r3 + drop_log[0] * 100 + drop_log[1] * 10 + drop_log[2];
}

// Verifies `move var` mutation, transfer out, and overwrite RAII teardown.
@test
func test_consuming_move_var_param_mutation_and_transfer(): int {
  drop_log = [];
  var items: [Boxed] = [];
  let b1 = Boxed { value = 4 };
  bump_and_store(move b1, items);
  testing.assert_eq(drop_log.size(), 0);

  let b2 = Boxed { value = 6 };
  let replaced = bump_and_replace(move b2);
  testing.assert_eq(drop_log.size(), 2);
  testing.assert_eq(drop_log[0], 11);
  testing.assert_eq(drop_log[1], 99);

  let kept = items[0].value;
  items.clear();
  testing.assert_eq(drop_log.size(), 3);
  testing.assert_eq(drop_log[2], 9);
  return kept * 1000 + replaced;
}

// Verifies `guard let/var ?= move opt`, `if var ?= move opt`, and `.extract()`.
@test
func test_consuming_optional_unwraps_if_and_guard(): int {
  drop_log = [];
  var sink: [Boxed] = [];

  let opt1: Boxed? = Boxed { value = 7 };
  guard let u1 ?= move opt1 else {
    return -1;
  }
  sink.push(move u1);
  testing.assert_eq(drop_log.size(), 0);

  let opt2: Boxed? = Boxed { value = 8 };
  if var u2 ?= move opt2 {
    u2.value = u2.value + 10;
    sink.push(move u2);
  }
  testing.assert_eq(drop_log.size(), 0);

  let opt_none: Boxed? = none;
  var missed = 0;
  if let _ ?= move opt_none {
    missed = -99;
  } else {
    missed = 1;
  }

  var stack = Stack {};
  stack.push(10);
  stack.push(20);
  guard var top ?= stack.head.extract() else {
    return -2;
  }
  top.val = top.val + 5;
  stack.head = top.next.extract();
  let sum = sink[0].value + sink[1].value + top.val + missed;
  sink.clear();
  testing.assert_eq(drop_log.size(), 2);
  return sum * 100 + drop_log.size();
}

// Verifies first-class `(move Tracked) -> int` function references and calls.
@test
func test_first_class_consuming_function_value(): int {
  drop_log = [];
  let consumer: (move Tracked) -> int = drop_in_callee;
  let t1 = Tracked { id = 5 };
  let v1 = consumer(move t1);
  let v2 = consumer(Tracked { id = 6 });
  testing.assert_eq(drop_log.size(), 2);
  testing.assert_eq(drop_log[0], 5);
  testing.assert_eq(drop_log[1], 6);
  return v1 * 100 + v2 * 10 + drop_log.size();
}
