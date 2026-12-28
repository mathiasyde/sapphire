// End-to-end tests for move-only traits (Phase 2):
// - Structs with __del__(), Ref<T>, and Coroutine<T>? implementing traits
// - LIFO RAII teardown on erased trait locals, overwritten var trait locals,
//   and heterogeneous [Trait] arrays across Python, Lua, and Native backends.

var DROP_LOG: [int] = [];

trait Token {
  func value(): int;
}

struct Tracked {
  var id: int;
}

impl Tracked {
  func __del__() {
    DROP_LOG.push(self.id);
  }
}

impl Token for Tracked {
  func value(): int {
    return self.id;
  }
}

struct Plain {
  var n: int;
}

impl Token for Plain {
  func value(): int {
    return self.n;
  }
}

struct NumBox {
  var v: int;
}

struct BoxedToken {
  var handle: Ref<NumBox>;
}

impl Token for BoxedToken {
  func value(): int {
    return self.handle.v;
  }
}

func make_seq(base: int): Coroutine<int> {
  yield base;
  yield base + 10;
}

trait StepToken {
  var func next_val(): int;
}

struct CoroHolder {
  var stream: Coroutine<int>?;
}

impl StepToken for CoroHolder {
  var func next_val(): int {
    if var co ?= self.stream {
      return co.step() ?? 0;
    }
    return 0;
  }
}

func encode_log(): int {
  var acc = 0;
  for entry in DROP_LOG {
    acc = acc * 10 + entry;
  }
  return acc;
}

@test
func test_trait_raii_lifo_teardown(): int {
  DROP_LOG = [];
  var sum = 0;
  {
    let first: Token = Tracked { id = 1 };
    let mid: Token = Plain { n = 5 };
    let second: Token = Tracked { id = 2 };
    sum = first.value() + mid.value() + second.value();
  }
  // LIFO drop order: second (2), then first (1) -> log 21, sum 8 -> 821.
  return sum * 100 + encode_log();
}

@test
func test_trait_var_overwrite_and_move_teardown(): int {
  DROP_LOG = [];
  var total = 0;
  {
    var slot: Token = Tracked { id = 3 };
    total += slot.value();
    // Overwriting drops Tracked(3) immediately.
    slot = Tracked { id = 4 };
    total += slot.value();
    // Moving transfers ownership so slot does not drop on scope exit.
    let moved: Token = move slot;
    total += moved.value();
  }
  // Drops: 3 (on overwrite), then 4 (on moved scope exit) -> 34; total = 11.
  return total * 100 + encode_log();
}

@test
func test_trait_array_heterogeneous_raii_and_ref(): int {
  DROP_LOG = [];
  var total = 0;
  {
    var items: [Token] = [];
    items.push(Tracked { id = 5 });
    items.push(BoxedToken { handle = Ref(NumBox { v = 20 }) });
    items.push(Tracked { id = 6 });
    items.push(Plain { n = 10 });
    for item in items {
      total += item.value();
    }
  }
  // LIFO container teardown: 6 then 5 -> 65; total = 41 -> 4165.
  return total * 100 + encode_log();
}

@test
func test_trait_with_coroutine_field(): int {
  var holder: StepToken = CoroHolder { stream = make_seq(7) };
  let first = holder.next_val();
  let second = holder.next_val();
  return first * 100 + second;
}

@test
func test_trait_concrete_copy_before_erasure(): int {
  let base = Plain { n = 9 };
  let first: Token = copy base;
  let second: Token = move base;
  return first.value() * 10 + second.value();
}
