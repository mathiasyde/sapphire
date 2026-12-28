// End-to-end tests for optional ownership extraction (`opt.extract()`, Phase 3):
// - Linked-list push_front / pop_front using Ref<Node>? without fake sentinels
// - Deterministic RAII __del__() counts (extracting does NOT drop the value)
// - var parameter extraction, nested T?? sentinel preservation,
//   array/map element extraction with single-evaluation indexing,
//   and module-level global extraction across Python, Lua, and Native backends.

var DROP_LOG: [int] = [];
var INDEX_CALLS: int = 0;
var GLOBAL_OPT: int? = none;

struct Tracked {
  var id: int;
}

impl Tracked {
  func __del__() {
    DROP_LOG.push(self.id);
  }
}

struct ListNode {
  var val: int;
  var next: Ref<ListNode>?;
}

struct LinkedList {
  var head: Ref<ListNode>?;
}

impl LinkedList {
  var func push_front(v: int) {
    let old_head = self.head.extract();
    self.head = Ref(ListNode { val = v, next = move old_head });
  }

  var func pop_front(): int? {
    var old = self.head.extract();
    if var node ?= old {
      self.head = node.next.extract();
      return node.val;
    }
    return none;
  }
}

func encode_log(): int {
  var acc = 0;
  for entry in DROP_LOG {
    acc = acc * 10 + entry;
  }
  return acc;
}

func extract_from_var_param(var slot: Tracked?): Tracked? {
  return slot.extract();
}

func bump_index(i: int): int {
  INDEX_CALLS += 1;
  return i;
}

@test
func test_linked_list_push_and_pop_front(): int {
  var list = LinkedList { head = none };
  list.push_front(1);
  list.push_front(2);
  list.push_front(3);
  let a = list.pop_front() ?? 0;
  let b = list.pop_front() ?? 0;
  let c = list.pop_front() ?? 0;
  let d = list.pop_front() ?? 9;
  return a * 1000 + b * 100 + c * 10 + d;
}

@test
func test_extract_raii_no_double_drop_and_var_param(): int {
  DROP_LOG = [];
  var sum = 0;
  {
    var slot: Tracked? = Tracked { id = 7 };
    let taken = extract_from_var_param(slot);
    // slot is now none; extracting again returns none and does not drop.
    let empty = slot.extract();
    if empty == none {
      sum += 1;
    }
    if let item ?= taken {
      sum += item.id;
    }
  }
  // Tracked(7) drops exactly once on scope exit -> log 7, sum 8 -> 87.
  return sum * 10 + encode_log();
}

@test
func test_extract_nested_optional_preserves_some_none(): int {
  var nested: int?? = none;
  // Store Some(none): outer is present, inner is none.
  var inner_none: int? = none;
  nested = inner_none;
  let extracted = nested.extract();
  var score = 0;
  // nested must now be outer none.
  if nested == none {
    score += 100;
  }
  // extracted must be outer Some with inner none.
  if let unwrapped ?= extracted {
    score += 10;
    if unwrapped == none {
      score += 1;
    }
  }
  return score;
}

@test
func test_extract_array_and_map_single_eval_index(): int {
  DROP_LOG = [];
  INDEX_CALLS = 0;
  var score = 0;
  {
    var arr: [Tracked?] = [Tracked { id = 4 }, Tracked { id = 5 }];
    let first = arr[bump_index(0)].extract();
    if arr[0] == none {
      score += 100;
    }
    if let t ?= first {
      score += t.id * 10;
    }
    var m: [String: Tracked?] = {};
    m["a"] = Tracked { id = 6 };
    let from_map = m["a"].extract();
    if m.contains("a") && m["a"] == none {
      score += 1000;
    }
    if let tm ?= from_map {
      score += tm.id;
    }
  }
  // INDEX_CALLS == 1, score == 1146.
  // Drops (LIFO): from_map(6), m(none), first(4), arr([none, 5] -> 5) -> 645.
  return INDEX_CALLS * 10000000 + score * 1000 + encode_log();
}

@test
func test_extract_global_and_self_reassignment(): int {
  GLOBAL_OPT = 42;
  let v1 = GLOBAL_OPT.extract() ?? 0;
  let v2 = GLOBAL_OPT.extract() ?? 9;
  var self_opt: Tracked? = Tracked { id = 3 };
  DROP_LOG = [];
  self_opt = self_opt.extract();
  let still_live = (self_opt != none) ? 1 : 0;
  return v1 * 1000 + v2 * 100 + still_live * 10 + encode_log();
}
