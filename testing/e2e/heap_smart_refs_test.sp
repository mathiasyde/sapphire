/*
 * E2E Test: heap_smart_refs_test.sp
 * Tests Ref<T>, SharedRef<T>, and WeakRef<T> with move semantics.
 */

struct Node {
  var val: int;
}

impl Node {
  func double_val(): int {
    return self.val * 2;
  }
}

@test
func test_unique_ref(): int {
  let r = Ref(Node { val = 21 });
  return r.double_val();
}

@test
func test_shared_ref_cycle_breaking(): int {
  let s1 = SharedRef(Node { val = 42 });
  let s2 = s1.share();
  let w = s1.downgrade();
  if let active ?= w.upgrade() {
    return active.val;
  }
  return 0;
}

@test
func test_shared_from_move(): int {
  var r = Ref(Node { val = 99 });
  let s = SharedRef(move r);
  return s.val;
}

trait TextureHandle {
  func width(): int;
}

struct MockTexture {
  var w: int;
}

impl TextureHandle for MockTexture {
  func width(): int {
    return self.w;
  }
}

struct AssetEntry {
  var name: String;
  var tex: TextureHandle;
  var tags: [String: int];
}

struct AssetCache {
  var entries: [String: SharedRef<AssetEntry>] = {};
}

impl AssetCache {
  func get_entry(key: String): SharedRef<AssetEntry>? {
    if let item ?= self.entries.get(key) {
      return item.share();
    }
    return none;
  }
}

func read_shared_asset(entry: SharedRef<AssetEntry>): int {
  let tag_val = entry.tags.get("tier") ?? 0;
  return entry.tex.width() + tag_val;
}

@test
func test_shared_ref_in_maps_with_trait_fields_and_aliases(): int {
  var cache = AssetCache {};
  let asset = SharedRef(AssetEntry {
    name = "hero",
    tex = MockTexture { w = 32 },
    tags = {"tier": 5},
  });
  cache.entries["hero"] = asset.share();
  cache.entries["path/hero"] = move asset;

  if let h ?= cache.entries.get("hero") {
    let alias = h.share();
    cache.entries["player"] = move alias;
  }

  var total = 0;
  if let a1 ?= cache.get_entry("hero") {
    total += read_shared_asset(a1);
  }
  if let a2 ?= cache.get_entry("path/hero") {
    total += read_shared_asset(a2);
  }
  if let a3 ?= cache.get_entry("player") {
    total += read_shared_asset(a3);
  }
  // 3 aliases * (32 + 5) = 111
  return total;
}

struct RefHolder {
  var item: Ref<Node>;
}

func read_ref_node(r: Ref<Node>): int {
  return r.val;
}

func read_opt_ref_node(r: Ref<Node>?): int {
  if let inner ?= r {
    return inner.val;
  }
  return 0;
}

@test
func test_ref_non_owning_param_borrows(): int {
  let r = Ref(Node { val = 10 });
  let h = RefHolder { item = Ref(Node { val = 20 }) };
  let arr: [Ref<Node>] = [Ref(Node { val = 30 })];

  // Local, struct field, and array element all borrow cleanly without moving.
  let a = read_ref_node(r) + read_opt_ref_node(r);
  let b = read_ref_node(h.item) + read_opt_ref_node(h.item);
  let c = read_ref_node(arr[0]) + read_opt_ref_node(arr[0]);
  // r remains live after non-owning calls.
  return a + b + c + r.val;
}

var ref_drops = 0;

struct DropNode {
  var tag: int;
}

impl DropNode {
  func __del__() {
    ref_drops += self.tag;
  }
}

func inspect_drop_ref(r: Ref<DropNode>): int {
  return r.tag;
}

func inspect_opt_drop_ref(r: Ref<DropNode>?): int {
  if let inner ?= r {
    return inner.tag;
  }
  return 0;
}

@test
func test_ref_param_borrow_vs_move_drop_timing(): int {
  ref_drops = 0;
  var score = 0;
  {
    var r = Ref(DropNode { tag = 7 });
    score += inspect_drop_ref(r);
    score += inspect_opt_drop_ref(r);
    // Borrowed calls must NOT drop `r`.
    if ref_drops == 0 {
      score += 100;
    }
    // Explicit move consumes `r` into a call-scoped temporary dropped on exit.
    score += inspect_drop_ref(move r);
    if ref_drops == 7 {
      score += 1000;
    }
  }
  // Scope exit must NOT double-drop `r`.
  if ref_drops == 7 {
    score += 10000;
  }
  // 7 + 7 + 100 + 7 + 1000 + 10000 = 11121
  return score;
}

struct ChainBox {
  var val: int;
}

impl ChainBox {
  func read(): int {
    return self.val;
  }

  var func bump(delta: int) {
    self.val += delta;
  }
}

@test
func test_optional_chaining_on_ref_and_shared_ref(): int {
  var opt_ref: Ref<ChainBox>? = Ref(ChainBox { val = 10 });
  opt_ref?.bump(5);
  let a = opt_ref?.val ?? 0;
  let b = opt_ref?.read() ?? 0;
  let opt_shared: SharedRef<ChainBox>? = SharedRef(ChainBox { val = 7 });
  let c = opt_shared?.val ?? 0;
  let d = opt_shared?.read() ?? 0;
  let empty: Ref<ChainBox>? = none;
  let e = empty?.val ?? 1;
  let f = empty?.read() ?? 2;
  // 15 + 15 + 7 + 7 + 1 + 2 = 47
  return a + b + c + d + e + f;
}
