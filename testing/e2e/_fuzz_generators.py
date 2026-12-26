"""Extended feature-family generators for the differential fuzzer.

Complements `testing/e2e/fuzz_diff.py` with generators covering:
- `String` / UTF-8 / f-strings and string methods,
- `float` / `NaN` structural equality and edge `i64` arithmetic,
- `Ref<T>`, `SharedRef<T>`, and `WeakRef<T>` lifecycle & upgrade semantics,
- `Arena`, `proto`, and `clone` CoW isolation & live mutation delegation,
- `FixedArray`, `var` param mutation, and structural `==` / `!=`,
- RAII containers with `.clear()`, `.remove()`, `.insert()`, and `.sort_by()`,
- Closures capturing non-`int` values (`String` and structs),
- Coroutines holding `Enum` and `Optional` locals live across `yield`.
"""

from __future__ import annotations

import random
from collections.abc import Callable

EXTENDED_PREAMBLE = """
struct FloatWrap {
  let x: float;
  let xs: [float];
}

struct RefBox {
  var value: int;
  let tag: String;
}

struct EmptyUnit {}

impl Evaluator for EmptyUnit {
  func eval(x: int): int {
    return x + 1;
  }

  func tag(): int {
    return 5;
  }
}

var eval_seq: int = 0;

func step_eval(tag: int): int {
  eval_seq = eval_seq * 7 + tag;
  return eval_seq;
}

func combine_order(a: int, b: int, c: int): int {
  return a * 100 + b * 10 + c;
}

func make_fallback_token(id: int, weight: int): int {
  let tok = Token { id = id, weight = weight };
  return tok.id * 3 + tok.weight;
}

func nested_raii_loop(limit: int, stop_at: int, weight: int): int {
  var total = 0;
  var outer = 0;
  while outer < limit {
    let outer_tok = Token { id = outer + 1, weight = weight };
    var inner = 0;
    while inner < limit {
      let inner_tok = Token { id = inner + 10, weight = weight };
      if inner == 0 {
        inner = inner + 1;
        continue;
      }
      total = total + outer_tok.id + inner_tok.id;
      if outer == stop_at && inner == stop_at {
        return total + outer_tok.weight;
      }
      if inner == limit - 1 {
        break;
      }
      inner = inner + 1;
    }
    outer = outer + 1;
  }
  return total;
}

proto BaseUnit {
  var hp: int = 10;
  var bonus: int = 2;
}

func bump_var(var x: int, delta: int): int {
  x = x + delta;
  return x;
}

func apply_str_fn(f: (String) -> int, s: String): int {
  return f(s);
}

func gen_enum_opt(seed: int): Coroutine<int> {
  var state = Mode.Low;
  var opt_n: int? = seed;
  var step_idx = 0;
  while step_idx < 3 {
    let cur = opt_n ?? 0;
    let m_val = match state {
      Low -> 1,
      Mid -> 2,
      High -> 3,
    };
    yield cur * m_val + step_idx;
    if step_idx == 0 {
      state = Mode.Mid;
      opt_n = none;
    } else {
      state = Mode.High;
      opt_n = seed + step_idx * 5;
    }
    step_idx = step_idx + 1;
  }
}
""".strip()


def _gen_strings_utf8_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits UTF-8 string methods, slicing, concatenation, and f-strings."""
  out_var = f"res_str_{idx}"
  word = rng.choice(("alpha", "beta", "gamma", "delta"))
  num = rng.randint(10, 99)
  code = (
    f'  let s_base_{idx} = "{word}_café_{num}";\n'
    f'  let s_fmt_{idx} = f"{{s_base_{idx}}}:{num}";\n'
    f'  let s_up_{idx} = s_base_{idx}.upper();\n'
    f'  let s_lo_{idx} = s_up_{idx}.lower();\n'
    f'  let s_sl_{idx} = s_base_{idx}.slice(0, 5);\n'
    f"  var {out_var} = s_fmt_{idx}.size() + s_sl_{idx}.size();\n"
    f'  if s_lo_{idx}.contains("{word}") {{ {out_var} += 17; }}\n'
    f'  if s_base_{idx}.starts_with("{word}") {{ {out_var} += 23; }}'
  )
  return code, out_var


def _gen_float_i64_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits float ops, NaN container/struct equality, and edge i64 div/mod."""
  out_var = f"res_num_{idx}"
  a = rng.randint(5, 19)
  b = rng.randint(2, 6)
  code = (
    f"  let nan_{idx} = 0.0 / 0.0;\n"
    f"  let arr_nan_{idx} = [nan_{idx}];\n"
    f"  let fw_{idx} = FloatWrap {{ x = nan_{idx}, xs = [nan_{idx}] }};\n"
    f"  let neg_div_{idx} = (-{a}) / {b};\n"
    f"  let neg_mod_{idx} = (-{a}) % {b};\n"
    f"  let big_i64_{idx} = (9007199254740991 / 2) - 4503599627370400;\n"
    f"  var {out_var} = neg_div_{idx} * 10 + neg_mod_{idx} + big_i64_{idx};\n"
    f"  if !(arr_nan_{idx} == arr_nan_{idx}) {{ {out_var} += 11; }}\n"
    f"  if !(arr_nan_{idx} == copy arr_nan_{idx}) {{ {out_var} += 13; }}\n"
    f"  if !(fw_{idx} == copy fw_{idx}) {{ {out_var} += 19; }}"
  )
  return code, out_var


def _gen_smart_refs_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits Ref, SharedRef, and WeakRef upgrade/expiry lifecycle checks."""
  out_var = f"res_ref_{idx}"
  v1 = rng.randint(3, 15)
  v2 = rng.randint(2, 9)
  code = (
    f"  var {out_var} = 0;\n"
    f'  var r_{idx} = Ref(RefBox {{ value = {v1}, tag = "r" }});\n'
    f"  r_{idx}.value = r_{idx}.value + {v2};\n"
    f"  {out_var} += r_{idx}.value;\n"
    f"  var w_{idx}: WeakRef<RefBox>? = none;\n"
    f"  {{\n"
    f"    let s_{idx} = SharedRef(move r_{idx});\n"
    f"    let s2_{idx} = s_{idx}.share();\n"
    f"    w_{idx} = s_{idx}.downgrade();\n"
    f"    if let wk ?= w_{idx} {{\n"
    f"      if let up ?= wk.upgrade() {{\n"
    f"        {out_var} += up.value + s2_{idx}.tag.size();\n"
    f"      }}\n"
    f"    }}\n"
    f"  }}\n"
    f"  if let wk2 ?= w_{idx} {{\n"
    f"    if wk2.upgrade() == none {{ {out_var} += 29; }}\n"
    f"  }}"
  )
  return code, out_var


def _gen_arena_proto_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits Arena + proto + clone CoW isolation and live delegation."""
  out_var = f"res_proto_{idx}"
  hp0 = rng.randint(10, 40)
  hp1 = rng.randint(50, 80)
  bonus1 = rng.randint(3, 12)
  code = (
    f"  var {out_var} = 0;\n"
    f"  {{\n"
    f"    var ar_{idx} = Arena();\n"
    f"    var p_{idx} = BaseUnit {{ hp = {hp0}, bonus = 2 }} in ar_{idx};\n"
    f"    let c1_{idx} = clone p_{idx} {{ self.hp = {hp1}; }};\n"
    f"    let c2_{idx} = clone p_{idx};\n"
    f"    p_{idx}.bonus = {bonus1};\n"
    f"    {out_var} = p_{idx}.hp + c1_{idx}.hp "
    f"+ c1_{idx}.bonus + c2_{idx}.bonus;\n"
    f"  }}"
  )
  return code, out_var


def _gen_fixed_array_var_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits FixedArray copy isolation, var param aliasing, and structural ==."""
  out_var = f"res_fix_{idx}"
  a = rng.randint(1, 9)
  b = rng.randint(1, 9)
  delta = rng.randint(2, 7)
  code = (
    f"  var fa_{idx}: [int; 3] = [{a}, {b}, {a + b}];\n"
    f"  var fb_{idx} = copy fa_{idx};\n"
    f"  let eq_before_{idx} = (fa_{idx} == fb_{idx});\n"
    f"  let bumped_{idx} = bump_var(fb_{idx}[1], {delta});\n"
    f"  let ne_after_{idx} = (fa_{idx} != fb_{idx});\n"
    f"  var {out_var} = fa_{idx}[1] + fb_{idx}[1] + bumped_{idx};\n"
    f"  if eq_before_{idx} {{ {out_var} += 31; }}\n"
    f"  if ne_after_{idx} {{ {out_var} += 37; }}"
  )
  return code, out_var


def _gen_raii_collections_block(
  rng: random.Random, idx: int
) -> tuple[str, str]:
  """Emits RAII containers with .clear(), .remove(), .insert(), .sort()."""
  out_var = f"res_rcol_{idx}"
  w1 = rng.randint(2, 6)
  w2 = rng.randint(2, 6)
  code = (
    f"  var ra_{idx}: [Token] = [\n"
    f"    Token {{ id = 3, weight = {w1} }},\n"
    f"    Token {{ id = 1, weight = {w2} }},\n"
    f"    Token {{ id = 2, weight = {w1} }},\n"
    f"  ];\n"
    f"  let _ = ra_{idx}.sort((a: Token, b: Token) -> a.id - b.id, "
    f"in_place = true);\n"
    f"  var {out_var} = ra_{idx}[0].id * 10 + ra_{idx}[2].id;\n"
    f"  if let rem_{idx} ?= ra_{idx}.remove(1) {{\n"
    f"    {out_var} += rem_{idx}.id;\n"
    f"  }}\n"
    f"  ra_{idx}.clear();\n"
    f"  var rm_{idx}: [String: Token] = {{}};\n"
    f'  rm_{idx}.insert("k", Token {{ id = 4, weight = {w1} }});\n'
    f'  rm_{idx}.insert("k", Token {{ id = 5, weight = {w2} }});\n'
    f"  rm_{idx}.clear();\n"
    f"  {out_var} += ra_{idx}.size() + rm_{idx}.size();"
  )
  return code, out_var


def _gen_non_int_closure_block(
  rng: random.Random, idx: int
) -> tuple[str, str]:
  """Emits closures capturing String and value struct state."""
  out_var = f"res_nclo_{idx}"
  pfx = rng.choice(("hi", "ok", "go"))
  slope = rng.randint(2, 5)
  bias = rng.randint(1, 7)
  code = (
    f'  let pfx_{idx} = "{pfx}_" + "tag";\n'
    f"  let ev_{idx} = LinearEval {{ slope = {slope}, bias = {bias} }};\n"
    f"  let fn_s_{idx} = (s: String) -> int {{\n"
    f"    return (pfx_{idx} + s).size() + ev_{idx}.slope + ev_{idx}.bias;\n"
    f"  }};\n"
    f'  let {out_var} = apply_str_fn(fn_s_{idx}, "xy") '
    f'+ apply_str_fn(fn_s_{idx}, "z");'
  )
  return code, out_var


def _gen_coro_enum_opt_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits coroutine with Enum & Optional state live across yield + reset."""
  out_var = f"res_ceo_{idx}"
  seed_v = rng.randint(2, 12)
  code = (
    f"  var ceo_{idx} = gen_enum_opt({seed_v});\n"
    f"  var {out_var} = 0;\n"
    f"  if let v1 ?= ceo_{idx}.step() {{ {out_var} += v1; }}\n"
    f"  if let v2 ?= ceo_{idx}.step() {{ {out_var} += v2; }}\n"
    f"  ceo_{idx}.reset();\n"
    f"  while !ceo_{idx}.is_done() {{\n"
    f"    if let vn ?= ceo_{idx}.step() {{ {out_var} += vn; }}\n"
    f"  }}"
  )
  return code, out_var


def _gen_self_alias_collections_block(
  rng: random.Random, idx: int
) -> tuple[str, str]:
  """Emits self-referential CoW array/map mutations and shared-copy checks."""
  out_var = f"res_salias_{idx}"
  v1 = rng.randint(2, 9)
  v2 = rng.randint(10, 20)
  code = (
    f'  var sa_{idx} = ["a_{v1}", "b_{v2}"];\n'
    f"  var sb_{idx} = copy sa_{idx};\n"
    f"  let head_{idx} = sa_{idx}[0];\n"
    f"  sa_{idx}.push(head_{idx});\n"
    f"  let tail_{idx} = sa_{idx}[sa_{idx}.size() - 1];\n"
    f"  sa_{idx}.insert(0, tail_{idx});\n"
    f'  var sm_{idx}: [String: int] = {{"k": {v1}, "m": {v2}}};\n'
    f"  var sm2_{idx} = copy sm_{idx};\n"
    f'  sm_{idx}["k"] = (sm_{idx}.get("k") ?? 0) + (sm2_{idx}.get("m") ?? 0);\n'
    f'  sm2_{idx}["m"] = (sm2_{idx}.get("m") ?? 0) + 1;\n'
    f"  let {out_var} = sa_{idx}.size() * 100 + sb_{idx}.size() * 10\n"
    f"    + sa_{idx}[0].size() + (sm_{idx}.get(\"k\") ?? 0)\n"
    f'    + (sm2_{idx}.get("k") ?? 0) + (sm2_{idx}.get("m") ?? 0);'
  )
  return code, out_var


def _gen_eval_order_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits side-effecting arg order, named arg order, and `??` short-circuit."""
  out_var = f"res_eval_{idx}"
  t1, t2, t3 = rng.randint(1, 3), rng.randint(4, 6), rng.randint(2, 5)
  use_some = rng.random() < 0.5
  opt_lit = str(rng.randint(10, 30)) if use_some else "none"
  code = (
    "  eval_seq = 0;\n"
    f"  let ord1_{idx} = combine_order(\n"
    f"    step_eval({t1}), step_eval({t2}), step_eval({t3})\n"
    "  );\n"
    f"  let ord2_{idx} = combine_order(\n"
    f"    c = step_eval({t3}), a = step_eval({t1}), b = step_eval({t2})\n"
    "  );\n"
    f"  let maybe_{idx}: int? = {opt_lit};\n"
    f"  let coal_{idx} = maybe_{idx} ?? make_fallback_token({t1}, {t2});\n"
    f"  let {out_var} = ord1_{idx} + ord2_{idx} + coal_{idx} + eval_seq;"
  )
  return code, out_var


def _gen_zst_composites_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits zero-sized structs in arrays, maps, optionals, and traits."""
  out_var = f"res_zst_{idx}"
  x_val = rng.randint(2, 12)
  opt_init = "EmptyUnit {}" if rng.random() < 0.5 else "none"
  code = (
    f"  var za_{idx}: [EmptyUnit] = [EmptyUnit {{}}, EmptyUnit {{}}];\n"
    f"  var zb_{idx} = copy za_{idx};\n"
    f"  zb_{idx}.push(EmptyUnit {{}});\n"
    f"  var zm_{idx}: [int: EmptyUnit] = {{1: EmptyUnit {{}}}};\n"
    f"  zm_{idx}[2] = EmptyUnit {{}};\n"
    f"  let zo_{idx}: EmptyUnit? = {opt_init};\n"
    f"  let ze_{idx}: Evaluator = EmptyUnit {{}};\n"
    f"  var {out_var} = za_{idx}.size() * 10 + zb_{idx}.size()\n"
    f"    + zm_{idx}.size() + eval_trait(ze_{idx}, {x_val});\n"
    f"  if za_{idx} == copy za_{idx} {{ {out_var} += 41; }}\n"
    f"  if let _ ?= zo_{idx} {{ {out_var} += 43; }}"
  )
  return code, out_var


def _gen_nested_raii_cf_block(rng: random.Random, idx: int) -> tuple[str, str]:
  """Emits nested loops with RAII locals across continue/break/early return."""
  out_var = f"res_rcf_{idx}"
  limit = rng.randint(3, 4)
  stop_at = rng.randint(1, limit - 1)
  weight = rng.randint(2, 5)
  code = f"  let {out_var} = nested_raii_loop({limit}, {stop_at}, {weight});"
  return code, out_var


EXTENDED_FEATURE_GENERATORS: tuple[
  tuple[str, Callable[[random.Random, int], tuple[str, str]]], ...
] = (
  ("strings_utf8", _gen_strings_utf8_block),
  ("float_i64", _gen_float_i64_block),
  ("smart_refs", _gen_smart_refs_block),
  ("arena_proto", _gen_arena_proto_block),
  ("fixed_array_var", _gen_fixed_array_var_block),
  ("raii_collections", _gen_raii_collections_block),
  ("non_int_closures", _gen_non_int_closure_block),
  ("coro_enum_opt", _gen_coro_enum_opt_block),
  ("self_alias_collections", _gen_self_alias_collections_block),
  ("eval_order_side_effects", _gen_eval_order_block),
  ("zst_composites", _gen_zst_composites_block),
  ("nested_raii_control_flow", _gen_nested_raii_cf_block),
)
