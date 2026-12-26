/*
 * E2E Test: explicit_copy_test.sp
 * Tests explicit `copy expr` semantics and custom `func __copy__()` dunder
 * hooks across Python and Lua 5.1 backends.
 */

struct Inventory {
  var items: [String];
  var gold: int;
}

struct Token {
  var id: int;
  var gen: int;
}

impl Token {
  func __copy__(): Token {
    return Token { id = self.id, gen = self.gen + 1 };
  }
}

var copy_raii_drops: [int] = [];

struct TrackedRes {
  var id: int;
}

impl TrackedRes {
  func __del__() {
    copy_raii_drops.push(self.id);
  }

  func __copy__(): TrackedRes {
    return TrackedRes { id = self.id * 10 };
  }
}

struct TokenHolder {
  var tokens: [Token];
}

struct RefBox {
  var val: int;
}

proto Target {
  var hp: int;
}

struct Squad {
  var leader: Target;
  var scores: [int];
}

@test
func test_explicit_copy_collections_and_struct(): int {
  var arr1: [int] = [1, 2, 3];
  var arr2 = copy arr1;
  arr2.push(4);

  var map1: [String: int] = {"a": 10};
  var map2 = copy map1;
  map2["a"] = 99;

  var inv1 = Inventory { items = ["sword"], gold = 50 };
  var inv2 = copy inv1;
  inv2.items.push("shield");
  inv2.gold = 80;

  // 3 + 4 + 10 + 99 + 1 + 2 + 50 + 80 = 249
  return arr1.size() + arr2.size() + map1["a"] + map2["a"] +
         inv1.items.size() + inv2.items.size() + inv1.gold + inv2.gold;
}

@test
func test_custom_copy_dunder_and_nested_dispatch(): int {
  let t1 = Token { id = 7, gen = 1 };
  let t2 = copy t1;

  let h1 = TokenHolder { tokens = [Token { id = 3, gen = 0 }] };
  let h2 = copy h1;

  // t1.gen(1) + t2.gen(2) + t2.id(7) + h1.tokens[0].gen(0) + h2.tokens[0].gen(1)
  return t1.gen + t2.gen + t2.id + h1.tokens[0].gen + h2.tokens[0].gen;
}

@test
func test_raii_struct_with_custom_copy_lifo_cleanup(): int {
  copy_raii_drops = [];
  if true {
    let r1 = TrackedRes { id = 2 };
    let r2 = copy r1;
    // r2 has id = 20, r1 has id = 2; LIFO drops: [20, 2]
  }
  return copy_raii_drops[0] * 100 + copy_raii_drops[1];
}

@test
func test_explicit_copy_ref_deep_independence(): int {
  var r1 = Ref(RefBox { val = 10 });
  var r2 = copy r1;
  r2.val = 55;
  return r1.val + r2.val;
}

@test
func test_explicit_copy_preserves_proto_identity(): int {
  var arena = Arena();
  var t = Target { hp = 40 } in arena;
  var s1 = Squad { leader = t, scores = [1, 2] };
  var s2 = copy s1;
  s2.scores.push(3);
  s2.leader.hp = 99;
  // s1.leader.hp == 99 (proto identity preserved), s1.scores.size() == 2,
  // s2.scores.size() == 3 -> 99 + 2 + 3 = 104
  return s1.leader.hp + s1.scores.size() + s2.scores.size();
}

@test
func test_local_borrow_in_place_mutation_and_implicit_move(): int {
  var invs: [Inventory] = [];
  var items: [String] = ["sword"];
  let inv = Inventory { items = items, gold = 50 };
  invs.push(inv);

  // Local mutable borrow mutates invs[0] in place without copy/writeback.
  var first = invs[0];
  first.gold += 25;
  first.items.push("potion");

  // NLL unfreezes `invs` after `first`'s last use; immutable borrow reads it.
  let view = invs[0];
  return view.gold + view.items.size();
}

proto BoxHolder {
  var box: RefBox;
}

func make_copied_box(): RefBox {
  var a = Arena();
  let h = BoxHolder { box = RefBox { val = 42 } } in a;
  return copy h.box;
}

@test
func test_copy_plain_struct_escapes_local_arena(): int {
  let out = make_copied_box();
  return out.val;
}

@test
func test_clear_collection_before_arena_reset(): int {
  var a = Arena();
  var items: [Target] = [Target { hp = 10 } in a];
  items.clear();
  a = Arena();
  items.push(Target { hp = 77 } in a);
  return items.size() * 100 + items[0].hp;
}

struct SharedBoxStore {
  var item: SharedRef<RefBox>;
}

impl SharedBoxStore {
  func __copy__(): SharedBoxStore {
    return SharedBoxStore { item = self.item.share() };
  }
}

func clone_optional_store(store: SharedBoxStore?): SharedBoxStore? {
  return copy store;
}

@test
func test_explicit_copy_optional_custom_copy_survives_drop(): int {
  var saved: SharedBoxStore? = none;
  {
    let local_store = SharedBoxStore {
      item = SharedRef(RefBox { val = 42 }),
    };
    saved = clone_optional_store(local_store);
  }
  let empty = clone_optional_store(none);
  var bonus = empty == none ? 1 : 0;
  if let s ?= saved {
    return s.item.val + bonus;
  }
  return -1;
}

struct UniqueRefHolder {
  var inner: Ref<RefBox>;
}

@test
func test_explicit_copy_optional_ref_and_struct_with_ref(): int {
  var r1: Ref<RefBox>? = Ref(RefBox { val = 10 });
  var r2: Ref<RefBox>? = copy r1;
  if var v ?= r2 {
    v.val = 99;
  }
  var opt_score = 0;
  if let a ?= r1 {
    if let b ?= r2 {
      opt_score = a.val * 100 + b.val;
    }
  }

  var h1 = UniqueRefHolder { inner = Ref(RefBox { val = 7 }) };
  var h2 = copy h1;
  h2.inner.val = 88;
  let holder_score = h1.inner.val * 100 + h2.inner.val;
  // 1099 + 788 = 1887
  return opt_score + holder_score;
}

@test
func test_explicit_copy_nested_optional_custom_copy(): int {
  var saved: SharedBoxStore?? = none;
  {
    let inner: SharedBoxStore?? = SharedBoxStore {
      item = SharedRef(RefBox { val = 55 }),
    };
    saved = copy inner;
  }
  if let outer ?= saved {
    if let store ?= outer {
      return store.item.val;
    }
  }
  return -1;
}

