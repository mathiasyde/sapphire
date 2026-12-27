struct Fighter {
  var hp: int;
}

impl Fighter {
  var func boost(amount: int) {
    self.hp += amount;
  }
}

enum Direction {
  North,
  South,
}

proto Slime {
  var hp: int;
}

var g_boss = Fighter { hp = 50 };

func apply_fn(f: (int) -> int, x: int): int {
  return f(x);
}

func swap_hp(var a: Fighter, var b: Fighter) {
  let tmp = a.hp;
  a.hp = b.hp;
  b.hp = tmp;
}

func sum_with_boss(other: Fighter): int {
  return other.hp + g_boss.hp;
}

func make_labeler(prefix: String, dir: Direction): () -> String {
  let tag = prefix;
  let heading = dir;
  return () -> String {
    return f"{tag}:{heading as String}";
  };
}

@test
func test_constant_index_pairwise_mut(): int {
  var party = [Fighter { hp = 10 }, Fighter { hp = 35 }];
  swap_hp(party[0], party[1]);
  var slots: [String: Fighter] = {
    "left": Fighter { hp = 2 },
    "right": Fighter { hp = 8 },
  };
  swap_hp(slots["left"], slots["right"]);
  return party[0].hp * 100 + party[1].hp + slots["left"].hp;
}

@test
func test_escaping_closure_copyable_captures(): String {
  let fn = make_labeler("go", Direction.North);
  return fn();
}

@test
func test_readonly_global_and_method_with_hof(): int {
  let doubled = apply_fn(x -> x * 2, 5);
  let before = sum_with_boss(g_boss);
  g_boss.boost(doubled);
  return before + g_boss.hp;
}

@test
func test_same_scope_destructorless_arena_order(): int {
  var chosen: Slime? = none;
  var arena = Arena();
  chosen = Slime { hp = 77 } in arena;
  if let s ?= chosen {
    return s.hp;
  }
  return 0;
}

func skill_banner(label: String, power: int): Coroutine<String> {
  yield f"{label}:{power}";
  yield f"{label}:done";
}

struct CastSlot {
  var stream: Coroutine<String>?;
}

impl CastSlot {
  var func begin(raw_name: String, power: int) {
    let label = f"{raw_name}";
    let co = skill_banner(label, power);
    self.stream = move co;
  }
}

@test
func test_stored_coroutine_with_immutable_string_param(): String {
  var slot = CastSlot {};
  var name = "Nova";
  slot.begin(name, 25);
  name = "Mutated";
  if var co ?= slot.stream {
    let first = co.step() ?? "";
    let second = co.step() ?? "";
    return f"{first}|{second}";
  }
  return "";
}

struct PairState {
  var a: int;
  var b: int;
  var items: [int];
}

func update_with_cb(var dst: int, cb: () -> int): int {
  dst += cb();
  return dst;
}

func run_mut_cb(var dst: int, cb: () -> void) {
  dst += 5;
  cb();
}

func push_and_read(var arr: [int], cb: () -> int): int {
  arr.push(cb());
  return arr.size();
}

@test
func test_local_const_indices_and_closure_field_paths(): int {
  var party = [Fighter { hp = 10 }, Fighter { hp = 20 }, Fighter { hp = 30 }];
  let i = 0;
  let j = i + 1;
  let k = j + 1;
  swap_hp(party[i], party[j]);
  swap_hp(party[j], party[k]);

  var state = PairState { a = 7, b = 3, items = [1, 2] };
  let r1 = update_with_cb(state.b, () -> state.a);
  run_mut_cb(state.b, () -> void {
    state.a += 10;
  });
  let reader = () -> state.a;
  let r2 = update_with_cb(state.b, reader);
  let len_after = push_and_read(state.items, () -> state.a);

  let cb = (x: int) -> int {
    state.a += 1;
    return x * 2;
  };
  let mapped = state.items.map(cb);

  // party: [20, 30, 10] -> sum 60
  // r1 = 3 + 7 = 10; run_mut_cb -> b=15, a=17; r2 = 15 + 17 = 32
  // len_after = 3 (items = [1, 2, 17]); mapped = [2, 4, 34] (sum 40), a=20
  return party[0].hp + party[1].hp + party[2].hp + r1 + r2 + len_after +
      mapped[2] + state.a;
}

func branch_local_borrow(mutate_first: bool): int {
  var a = Fighter { hp = 10 };
  let b = a;
  if mutate_first {
    a.hp = 25;
  } else {
    return b.hp + 1;
  }
  return a.hp;
}

func branch_guard_map(drop_key: bool): int {
  var scores: [String: int] = {"a": 10, "b": 20};
  guard var val ?= scores.get("a") else { return -1; }
  if drop_key {
    scores.remove("a");
  } else {
    val = 42;
  }
  return scores.size() * 100 + (scores.get("a") ?? 0);
}

func branch_match_arms(mode: int): int {
  var a = Fighter { hp = 7 };
  let b = a;
  let picked = match mode {
    1 -> {
      a.hp = 30;
      yield a.hp;
    },
    2 -> {
      let prev = b.hp;
      a.hp = prev + 5;
      yield a.hp;
    },
    ... -> b.hp
  };
  return picked;
}

@test
func test_branch_aware_nll_if_else_and_match(): int {
  let r1 = branch_local_borrow(true) + branch_local_borrow(false);
  let r2 = branch_guard_map(true) + branch_guard_map(false);
  let r3 = branch_match_arms(1) + branch_match_arms(2) + branch_match_arms(3);
  return r1 + r2 + r3;
}
