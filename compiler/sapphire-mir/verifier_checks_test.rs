//! Negative and positive unit tests for `verifier/checks.rs` type compatibility rules.

use super::checks::{is_valid_map_key_type, ResolvedType};
use super::{verify_mir, MirVerifier, VerifyOptions};
use crate::ir::{
    AggregateKind, BasicBlock, BinOp, Callee, CloneOverride, FuncKind, LocalDecl, Lvalue,
    MirFunction, MirProgram, MirSpan, Operand, Rvalue, Statement, Terminator, UnOp,
    MIR_SCHEMA_VERSION,
};
use crate::types::{
    ConstValue, EnumVariantDef, FieldDef, MirType, MirTypeDef, ReceiverKind, TraitImplEntry,
    TraitMethodSig, TypeDefKind, TypeId,
};

const T_INT: TypeId = 0;
const T_FLOAT: TypeId = 1;
const T_BOOL: TypeId = 2;
const T_VOID: TypeId = 3;
const T_STR: TypeId = 4;
const T_ARENA: TypeId = 5;
const T_RANGE: TypeId = 6;
const T_OPT_INT: TypeId = 7;
const T_ARR_INT: TypeId = 8;
const T_FIX_INT_2: TypeId = 9;
const T_MAP_STR_INT: TypeId = 10;
const T_MULTI_INT_BOOL: TypeId = 11;
const T_FN_INT_TO_BOOL: TypeId = 12;
const T_BORROW_FN: TypeId = 13;
const T_STRUCT_POINT: TypeId = 14;
const T_PROTO_MOB: TypeId = 15;
const T_ENUM_COLOR: TypeId = 16;
const T_ENUM_TAG: TypeId = 17;
const T_TRAIT_UNION: TypeId = 18;
const T_DYN_TRAIT: TypeId = 19;
const T_REF_INT: TypeId = 20;
const T_SHARED_INT: TypeId = 21;
const T_WEAK_INT: TypeId = 22;
const T_CORO_INT: TypeId = 23;
const T_BORROW_PROTO: TypeId = 24;
const T_STRUCT_ENV: TypeId = 25;
const T_STRUCT_OTHER: TypeId = 26;

const DEF_POINT: u32 = 0;
const DEF_MOB: u32 = 1;
const DEF_COLOR: u32 = 2;
const DEF_TAG: u32 = 3;
const DEF_TRAIT: u32 = 4;
const DEF_ENV: u32 = 5;
const DEF_OTHER: u32 = 6;

fn base_types() -> Vec<MirType> {
    vec![
        MirType::Int,
        MirType::Float,
        MirType::Bool,
        MirType::Void,
        MirType::String,
        MirType::Arena,
        MirType::Range,
        MirType::Optional { inner: T_INT },
        MirType::Array { elem: T_INT },
        MirType::FixedArray {
            elem: T_INT,
            length: 2,
        },
        MirType::Map {
            key: T_STR,
            value: T_INT,
        },
        MirType::MultiReturn {
            types: vec![T_INT, T_BOOL],
        },
        MirType::Function {
            params: vec![T_INT],
            return_type: T_BOOL,
        },
        MirType::Borrow {
            inner: T_FN_INT_TO_BOOL,
            mutable: false,
        },
        MirType::Struct { def_id: DEF_POINT },
        MirType::Proto { def_id: DEF_MOB },
        MirType::Enum { def_id: DEF_COLOR },
        MirType::Enum { def_id: DEF_TAG },
        MirType::TraitUnion { def_id: DEF_TRAIT },
        MirType::DynamicTrait { def_id: DEF_TRAIT },
        MirType::Ref { inner: T_INT },
        MirType::SharedRef { inner: T_INT },
        MirType::WeakRef { inner: T_INT },
        MirType::Coroutine {
            coroutine_id: 0,
            yield_type: T_INT,
        },
        MirType::Borrow {
            inner: T_PROTO_MOB,
            mutable: false,
        },
        MirType::Struct { def_id: DEF_ENV },
        MirType::Struct { def_id: DEF_OTHER },
    ]
}

fn struct_def(
    id: u32,
    name: &str,
    fields: Vec<FieldDef>,
    traits: Vec<TraitImplEntry>,
) -> MirTypeDef {
    MirTypeDef {
        id,
        name: name.to_string(),
        kind: TypeDefKind::Struct {
            fields,
            destructor: None,
            copy_hook: None,
            has_diamond_destructor: false,
            parent_destructors: vec![],
            traits,
        },
    }
}

fn field(name: &str, type_id: TypeId, mutable: bool) -> FieldDef {
    FieldDef {
        name: name.to_string(),
        type_id,
        mutable,
    }
}

fn base_type_defs() -> Vec<MirTypeDef> {
    vec![
        struct_def(
            DEF_POINT,
            "Point",
            vec![field("x", T_INT, true), field("ok", T_BOOL, false)],
            vec![TraitImplEntry {
                trait_def: DEF_TRAIT,
                methods: vec![],
            }],
        ),
        MirTypeDef {
            id: DEF_MOB,
            name: "Mob".to_string(),
            kind: TypeDefKind::Proto {
                fields: vec![field("hp", T_INT, true)],
                parent: None,
                destructor: None,
                traits: vec![],
            },
        },
        MirTypeDef {
            id: DEF_COLOR,
            name: "Color".to_string(),
            kind: TypeDefKind::Enum {
                variants: vec![EnumVariantDef {
                    name: "Red".to_string(),
                    value: ConstValue::Int { value: 0 },
                }],
                is_string_backed: false,
            },
        },
        MirTypeDef {
            id: DEF_TAG,
            name: "Tag".to_string(),
            kind: TypeDefKind::Enum {
                variants: vec![EnumVariantDef {
                    name: "Info".to_string(),
                    value: ConstValue::String {
                        value: "info".to_string(),
                    },
                }],
                is_string_backed: true,
            },
        },
        MirTypeDef {
            id: DEF_TRAIT,
            name: "Speak".to_string(),
            kind: TypeDefKind::Trait {
                is_arena_safe: false,
                methods: vec![
                    TraitMethodSig {
                        name: "label".to_string(),
                        params: vec![T_INT],
                        return_type: T_BOOL,
                        receiver_kind: ReceiverKind::Immutable,
                    },
                    TraitMethodSig {
                        name: "tag".to_string(),
                        params: vec![T_INT],
                        return_type: T_INT,
                        receiver_kind: ReceiverKind::Static,
                    },
                ],
                implementors: vec![DEF_POINT],
            },
        },
        struct_def(DEF_ENV, "Env", vec![], vec![]),
        struct_def(DEF_OTHER, "Other", vec![], vec![]),
    ]
}

fn base_program(functions: Vec<MirFunction>) -> MirProgram {
    MirProgram {
        schema_version: MIR_SCHEMA_VERSION.to_string(),
        types: base_types(),
        type_defs: base_type_defs(),
        globals: vec![],
        init_globals: None,
        functions,
        entry_point: None,
    }
}

fn assign(local: u32, rvalue: Rvalue) -> Statement {
    Statement::Assign {
        lvalue: Lvalue::local(local),
        rvalue,
        span: MirSpan::default(),
    }
}

fn assign_const(local: u32, value: ConstValue, type_id: TypeId) -> Statement {
    assign(
        local,
        Rvalue::Use {
            operand: Operand::Const { value, type_id },
        },
    )
}

const fn const_int(value: i64) -> Operand {
    Operand::Const {
        value: ConstValue::Int { value },
        type_id: T_INT,
    }
}

const fn const_bool(value: bool) -> Operand {
    Operand::Const {
        value: ConstValue::Bool { value },
        type_id: T_BOOL,
    }
}

fn const_str(value: &str) -> Operand {
    Operand::Const {
        value: ConstValue::String {
            value: value.to_string(),
        },
        type_id: T_STR,
    }
}

const fn copy_local(id: u32) -> Operand {
    Operand::Copy {
        lvalue: Lvalue::local(id),
    }
}

const fn borrow_local(id: u32) -> Operand {
    Operand::Borrow {
        lvalue: Lvalue::local(id),
    }
}

fn call_block(id: u32, callee: Callee, args: Vec<Operand>, dest: u32, next: u32) -> BasicBlock {
    BasicBlock {
        id,
        statements: vec![],
        terminator: Terminator::Call {
            callee,
            args,
            dest: Lvalue::local(dest),
            next_block: next,
            span: MirSpan::default(),
        },
    }
}

fn single_block_fn(
    id: u32,
    params: Vec<u32>,
    return_type: TypeId,
    locals: Vec<LocalDecl>,
    statements: Vec<Statement>,
) -> MirFunction {
    MirFunction {
        id,
        name: format!("fn_{id}"),
        kind: FuncKind::Normal,
        params,
        return_type,
        locals,
        blocks: vec![BasicBlock {
            id: 0,
            statements,
            terminator: Terminator::Return,
        }],
        span: MirSpan::default(),
    }
}

fn has_err(errors: &[String], needle: &str) -> bool {
    errors.iter().any(|err| err.contains(needle))
}

#[test]
fn mir_types_match_and_resolved_matches_mir_cover_borrows_and_map_keys() {
    let prog = base_program(vec![]);
    let verifier = MirVerifier::new(&prog, VerifyOptions::default());

    assert!(is_valid_map_key_type(&MirType::String));
    assert!(is_valid_map_key_type(&MirType::Int));
    assert!(is_valid_map_key_type(&MirType::Enum { def_id: DEF_COLOR }));
    assert!(!is_valid_map_key_type(&MirType::Float));
    assert!(!is_valid_map_key_type(&MirType::Struct {
        def_id: DEF_POINT
    }));
    assert!(!is_valid_map_key_type(&MirType::Array { elem: T_INT }));

    let imm_ref = MirType::Borrow {
        inner: T_INT,
        mutable: false,
    };
    let mut_ref = MirType::Borrow {
        inner: T_INT,
        mutable: true,
    };
    assert!(verifier.mir_types_match(&mut_ref, &imm_ref, 0));
    assert!(!verifier.mir_types_match(&imm_ref, &mut_ref, 0));
    assert!(verifier.mir_types_match(&MirType::Int, &MirType::Bool, 65));

    let borrowed_imm = ResolvedType::Borrowed {
        inner: MirType::Int,
        mutable: false,
    };
    let borrowed_mut = ResolvedType::Borrowed {
        inner: MirType::Int,
        mutable: true,
    };
    assert!(!verifier.resolved_matches_mir(&borrowed_imm, &MirType::Int));
    assert!(!verifier.resolved_matches_mir(&borrowed_imm, &mut_ref));
    assert!(verifier.resolved_matches_mir(&borrowed_mut, &imm_ref));
    assert!(verifier.resolved_matches_mir(&borrowed_mut, &mut_ref));
}

#[test]
fn mir_types_match_covers_wrappers_maps_arrays_multireturn_and_functions() {
    let prog = base_program(vec![]);
    let verifier = MirVerifier::new(&prog, VerifyOptions::default());

    for tid in [
        T_INT,
        T_FLOAT,
        T_BOOL,
        T_VOID,
        T_STR,
        T_ARENA,
        T_RANGE,
        T_OPT_INT,
        T_ARR_INT,
        T_FIX_INT_2,
        T_MAP_STR_INT,
        T_MULTI_INT_BOOL,
        T_FN_INT_TO_BOOL,
        T_STRUCT_POINT,
        T_PROTO_MOB,
        T_ENUM_COLOR,
        T_TRAIT_UNION,
        T_DYN_TRAIT,
        T_REF_INT,
        T_SHARED_INT,
        T_WEAK_INT,
        T_CORO_INT,
    ] {
        let ty = &prog.types[tid as usize];
        assert!(verifier.mir_types_match(ty, ty, 0));
    }

    assert!(!verifier.mir_types_match(
        &MirType::FixedArray {
            elem: T_INT,
            length: 2,
        },
        &MirType::FixedArray {
            elem: T_INT,
            length: 3,
        },
        0,
    ));
    assert!(!verifier.mir_types_match(
        &MirType::MultiReturn { types: vec![T_INT] },
        &MirType::MultiReturn {
            types: vec![T_INT, T_BOOL],
        },
        0,
    ));
    assert!(!verifier.mir_types_match(
        &MirType::Function {
            params: vec![T_INT],
            return_type: T_BOOL,
        },
        &MirType::Function {
            params: vec![T_INT],
            return_type: T_INT,
        },
        0,
    ));
    assert!(!verifier.mir_types_match(
        &MirType::Array { elem: 999 },
        &MirType::Array { elem: T_INT },
        0,
    ));
}

#[test]
fn verify_const_matches_type_rejects_mismatched_and_non_finite_consts() {
    let f = single_block_fn(
        0,
        vec![],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::temp(1, T_BOOL),
            LocalDecl::temp(2, T_INT),
            LocalDecl::temp(3, T_ENUM_COLOR),
            LocalDecl::temp(4, T_OPT_INT),
        ],
        vec![
            assign_const(1, ConstValue::Int { value: 1 }, T_BOOL),
            assign_const(2, ConstValue::Float { value: f64::NAN }, T_INT),
            assign_const(2, ConstValue::Bool { value: true }, T_INT),
            assign_const(2, ConstValue::String { value: "x".into() }, T_INT),
            assign_const(2, ConstValue::Void, T_INT),
            assign_const(2, ConstValue::None, T_INT),
            assign_const(
                2,
                ConstValue::EnumVariant {
                    def_id: DEF_COLOR,
                    variant: "Red".into(),
                },
                T_INT,
            ),
            assign_const(
                3,
                ConstValue::EnumVariant {
                    def_id: DEF_COLOR,
                    variant: "Blue".into(),
                },
                T_ENUM_COLOR,
            ),
            assign_const(2, ConstValue::FuncItem { func_id: 99 }, T_INT),
            assign_const(4, ConstValue::None, T_OPT_INT),
        ],
    );
    let errors = verify_mir(&base_program(vec![f]), VerifyOptions::default());
    for expected in [
        "IntConst requires Int",
        "non-finite FloatConst",
        "FloatConst requires Float",
        "BoolConst requires Bool",
        "StringConst requires String",
        "VoidConst requires Void",
        "NoneConst requires Optional/handle",
        "EnumVariantConst def 2 does not match",
        "unknown variant \"Blue\" for enum Color",
        "FuncItemConst requires Function type",
    ] {
        assert!(
            has_err(&errors, expected),
            "missing `{expected}` in {errors:?}"
        );
    }
}

#[test]
fn verify_binary_ops_reject_borrowed_mismatched_and_unsupported_types() {
    let bin = |dst: u32, op: BinOp, lhs: Operand, rhs: Operand| {
        assign(dst, Rvalue::BinaryOp { op, lhs, rhs })
    };
    let f = single_block_fn(
        0,
        vec![1, 2],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::named(1, "x", T_INT, false),
            LocalDecl::named(2, "arr", T_ARR_INT, false),
            LocalDecl::temp(3, T_INT),
            LocalDecl::temp(4, T_BOOL),
        ],
        vec![
            bin(3, BinOp::Add, borrow_local(1), const_int(1)),
            bin(3, BinOp::Add, const_int(1), const_bool(true)),
            bin(4, BinOp::Add, const_bool(true), const_bool(false)),
            bin(4, BinOp::Lt, const_bool(true), const_bool(false)),
            bin(4, BinOp::Eq, copy_local(2), copy_local(2)),
            bin(3, BinOp::Add, const_int(1), const_int(2)),
            bin(4, BinOp::Lt, const_int(1), const_int(2)),
            bin(4, BinOp::Eq, const_int(1), const_int(2)),
        ],
    );
    let errors = verify_mir(&base_program(vec![f]), VerifyOptions::default());
    for expected in [
        "BinaryOp Add cannot operate on borrowed operands",
        "BinaryOp Add operand type mismatch",
        "BinaryOp Add requires Int or Float",
        "BinaryOp Lt requires Int or Float",
        "BinaryOp Eq unsupported operand type",
    ] {
        assert!(
            has_err(&errors, expected),
            "missing `{expected}` in {errors:?}"
        );
    }
}

#[test]
fn verify_unary_ops_reject_borrowed_and_wrong_operand_types() {
    let f = single_block_fn(
        0,
        vec![1],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::named(1, "x", T_INT, false),
            LocalDecl::temp(2, T_INT),
            LocalDecl::temp(3, T_BOOL),
        ],
        vec![
            assign(
                2,
                Rvalue::UnaryOp {
                    op: UnOp::Neg,
                    operand: borrow_local(1),
                },
            ),
            assign(
                3,
                Rvalue::UnaryOp {
                    op: UnOp::Neg,
                    operand: const_bool(true),
                },
            ),
            assign(
                3,
                Rvalue::UnaryOp {
                    op: UnOp::Not,
                    operand: const_int(1),
                },
            ),
            assign(
                2,
                Rvalue::UnaryOp {
                    op: UnOp::Neg,
                    operand: const_int(1),
                },
            ),
            assign(
                3,
                Rvalue::UnaryOp {
                    op: UnOp::Not,
                    operand: const_bool(true),
                },
            ),
        ],
    );
    let errors = verify_mir(&base_program(vec![f]), VerifyOptions::default());
    assert!(has_err(
        &errors,
        "UnaryOp Neg cannot operate on borrowed operand"
    ));
    assert!(has_err(&errors, "UnaryOp Neg requires Int or Float"));
    assert!(has_err(&errors, "UnaryOp Not requires Bool"));
}

#[test]
fn verify_casts_accept_valid_and_reject_borrowed_or_string_enum_casts() {
    let cast = |dst: u32, op: Operand, tgt: TypeId| {
        assign(
            dst,
            Rvalue::Cast {
                operand: op,
                target_type: tgt,
            },
        )
    };
    let f = single_block_fn(
        0,
        vec![1, 2, 3],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::named(1, "x", T_INT, false),
            LocalDecl::named(2, "tag", T_ENUM_TAG, false),
            LocalDecl::named(3, "color", T_ENUM_COLOR, false),
            LocalDecl::temp(4, T_FLOAT),
            LocalDecl::temp(5, T_INT),
            LocalDecl::temp(6, T_STR),
            LocalDecl::temp(7, T_ENUM_TAG),
            LocalDecl::temp(8, T_BOOL),
        ],
        vec![
            cast(4, borrow_local(1), T_FLOAT),
            cast(7, const_int(0), T_ENUM_TAG),
            cast(5, copy_local(2), T_INT),
            cast(
                8,
                Operand::Const {
                    value: ConstValue::Float { value: 1.5 },
                    type_id: T_FLOAT,
                },
                T_BOOL,
            ),
            cast(5, copy_local(3), T_INT),
            cast(6, copy_local(2), T_STR),
        ],
    );
    let errors = verify_mir(&base_program(vec![f]), VerifyOptions::default());
    assert!(has_err(&errors, "Cast cannot operate on borrowed operand"));
    assert!(has_err(
        &errors,
        "unsupported Cast from Int to Enum { def_id: 3 }"
    ));
    assert!(has_err(
        &errors,
        "unsupported Cast from Enum { def_id: 3 } to Int"
    ));
    assert!(has_err(&errors, "unsupported Cast from Float to Bool"));
}

#[test]
fn verify_struct_and_proto_aggregates_reject_bad_def_count_and_field_types() {
    let f = single_block_fn(
        0,
        vec![],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::temp(1, T_STRUCT_POINT),
            LocalDecl::temp(2, T_PROTO_MOB),
        ],
        vec![
            assign(
                1,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Struct { def_id: DEF_COLOR },
                    fields: vec![],
                },
            ),
            assign(
                1,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Struct { def_id: DEF_POINT },
                    fields: vec![const_int(1)],
                },
            ),
            assign(
                1,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Struct { def_id: DEF_POINT },
                    fields: vec![const_int(1), const_int(2)],
                },
            ),
            assign(
                2,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Struct { def_id: DEF_MOB },
                    fields: vec![const_int(100)],
                },
            ),
        ],
    );
    let errors = verify_mir(&base_program(vec![f]), VerifyOptions::default());
    assert!(has_err(
        &errors,
        "StructAggregate references non-struct def 2"
    ));
    assert!(has_err(
        &errors,
        "StructAggregate Point expects 2 fields, got 1"
    ));
    assert!(has_err(
        &errors,
        "StructAggregate Point.ok (field 1) type mismatch"
    ));
}

#[test]
fn verify_array_fixed_array_and_optional_aggregates_reject_mismatches() {
    let f = single_block_fn(
        0,
        vec![],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::temp(1, T_ARR_INT),
            LocalDecl::temp(2, T_FIX_INT_2),
            LocalDecl::temp(3, T_OPT_INT),
        ],
        vec![
            assign(
                1,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Array { elem_type: T_INT },
                    fields: vec![const_int(1), const_bool(true)],
                },
            ),
            assign(
                2,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::FixedArray {
                        elem_type: T_INT,
                        length: 2,
                    },
                    fields: vec![const_bool(false)],
                },
            ),
            assign(
                3,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Optional { inner_type: T_INT },
                    fields: vec![],
                },
            ),
            assign(
                3,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Optional { inner_type: T_INT },
                    fields: vec![const_bool(true)],
                },
            ),
        ],
    );
    let errors = verify_mir(&base_program(vec![f]), VerifyOptions::default());
    for expected in [
        "ArrayAggregate elem 1 mismatch",
        "FixedArrayAggregate expects 2 elements, got 1",
        "FixedArrayAggregate elem 0 mismatch",
        "OptionalAggregate requires exactly 1 operand",
        "OptionalAggregate operand mismatch",
    ] {
        assert!(
            has_err(&errors, expected),
            "missing `{expected}` in {errors:?}"
        );
    }
}

#[test]
fn verify_map_and_multireturn_aggregates_reject_bad_keys_arity_and_slots() {
    let f = single_block_fn(
        0,
        vec![],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::temp(1, T_MAP_STR_INT),
            LocalDecl::temp(2, T_MULTI_INT_BOOL),
        ],
        vec![
            assign(
                1,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Map {
                        key_type: T_FLOAT,
                        value_type: T_INT,
                    },
                    fields: vec![const_int(1)],
                },
            ),
            assign(
                1,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::Map {
                        key_type: T_STR,
                        value_type: T_INT,
                    },
                    fields: vec![const_int(1), const_bool(true)],
                },
            ),
            assign(
                2,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::MultiReturn,
                    fields: vec![const_int(1)],
                },
            ),
            assign(
                2,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::MultiReturn,
                    fields: vec![const_int(1), const_bool(true), const_int(3)],
                },
            ),
            assign(
                2,
                Rvalue::Aggregate {
                    aggregate_kind: AggregateKind::MultiReturn,
                    fields: vec![const_int(1), const_int(2)],
                },
            ),
        ],
    );
    let errors = verify_mir(&base_program(vec![f]), VerifyOptions::default());
    for expected in [
        "MapAggregate key must be String, Int, or Enum",
        "MapAggregate requires even key/value operands",
        "MapAggregate key 0 mismatch",
        "MapAggregate value 0 mismatch",
        "MultiReturnAggregate requires >= 2 operands",
        "MultiReturnAggregate has 3 slots, dest expects 2",
        "MultiReturnAggregate slot 1 mismatch",
    ] {
        assert!(
            has_err(&errors, expected),
            "missing `{expected}` in {errors:?}"
        );
    }
}

#[test]
fn verify_make_closure_rejects_non_closure_bad_env_and_bad_dest() {
    let mut closure_fn = single_block_fn(
        1,
        vec![1],
        T_VOID,
        vec![LocalDecl::temp(0, T_VOID), LocalDecl::temp(1, T_STRUCT_ENV)],
        vec![],
    );
    closure_fn.kind = FuncKind::Closure { env_def: DEF_ENV };

    let caller = single_block_fn(
        0,
        vec![1],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::named(1, "other", T_STRUCT_OTHER, false),
            LocalDecl::temp(2, T_INT),
            LocalDecl::temp(3, T_FN_INT_TO_BOOL),
        ],
        vec![
            assign(
                2,
                Rvalue::MakeClosure {
                    func_id: 0,
                    env: copy_local(1),
                },
            ),
            assign(
                3,
                Rvalue::MakeClosure {
                    func_id: 1,
                    env: copy_local(1),
                },
            ),
        ],
    );
    let errors = verify_mir(
        &base_program(vec![caller, closure_fn]),
        VerifyOptions::default(),
    );
    assert!(has_err(&errors, "MakeClosure func 0 is not a ClosureFunc"));
    assert!(has_err(&errors, "MakeClosure dest must be Function"));
    assert!(has_err(&errors, "MakeClosure env type"));
}

#[test]
fn verify_make_trait_rejects_non_trait_non_implementor_and_value_mismatch() {
    let caller = single_block_fn(
        0,
        vec![1, 2, 3],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::named(1, "other", T_STRUCT_OTHER, false),
            LocalDecl::named(2, "pt", T_STRUCT_POINT, false),
            LocalDecl::named(3, "mob", T_PROTO_MOB, false),
            LocalDecl::temp(4, T_TRAIT_UNION),
            LocalDecl::temp(5, T_DYN_TRAIT),
        ],
        vec![
            assign(
                4,
                Rvalue::MakeTraitUnion {
                    value: copy_local(1),
                    trait_def: DEF_POINT,
                    concrete_def: DEF_COLOR,
                },
            ),
            assign(
                4,
                Rvalue::MakeTraitUnion {
                    value: copy_local(2),
                    trait_def: DEF_TRAIT,
                    concrete_def: DEF_OTHER,
                },
            ),
            assign(
                5,
                Rvalue::MakeDynamicTrait {
                    value: copy_local(3),
                    trait_def: DEF_TRAIT,
                    concrete_def: DEF_MOB,
                },
            ),
        ],
    );
    let errors = verify_mir(&base_program(vec![caller]), VerifyOptions::default());
    assert!(has_err(&errors, "trait_def 0 is not a Trait"));
    assert!(has_err(&errors, "concrete_def 2 is not Struct/Proto"));
    assert!(has_err(
        &errors,
        "concrete_def 6 is not an implementor of Speak"
    ));
    assert!(has_err(&errors, "MakeTrait value"));
}

#[test]
fn verify_clone_proto_validates_operand_kind_and_override_fields() {
    let f = single_block_fn(
        0,
        vec![1, 2],
        T_VOID,
        vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::named(1, "mob", T_PROTO_MOB, false),
            LocalDecl::named(2, "mob_ref", T_BORROW_PROTO, false),
            LocalDecl::temp(3, T_PROTO_MOB),
        ],
        vec![
            assign(
                3,
                Rvalue::CloneProto {
                    proto: const_int(1),
                    arena: None,
                    overrides: vec![],
                },
            ),
            assign(
                3,
                Rvalue::CloneProto {
                    proto: borrow_local(1),
                    arena: None,
                    overrides: vec![
                        CloneOverride {
                            field_index: 5,
                            value: const_int(1),
                        },
                        CloneOverride {
                            field_index: 0,
                            value: const_bool(true),
                        },
                    ],
                },
            ),
            assign(
                3,
                Rvalue::CloneProto {
                    proto: copy_local(2),
                    arena: None,
                    overrides: vec![CloneOverride {
                        field_index: 0,
                        value: const_int(50),
                    }],
                },
            ),
        ],
    );
    let errors = verify_mir(&base_program(vec![f]), VerifyOptions::default());
    assert!(has_err(&errors, "CloneProto operand must be Proto"));
    assert!(has_err(
        &errors,
        "CloneProto override field 5 out of range for Mob"
    ));
    assert!(has_err(&errors, "CloneProto override field 0 mismatch"));
}

#[test]
fn verify_direct_calls_reject_bad_arity_args_and_dest() {
    let target_fn = single_block_fn(
        1,
        vec![1],
        T_BOOL,
        vec![
            LocalDecl::temp(0, T_BOOL),
            LocalDecl::named(1, "n", T_INT, false),
        ],
        vec![assign_const(0, ConstValue::Bool { value: true }, T_BOOL)],
    );
    let caller = MirFunction {
        id: 0,
        name: "caller".to_string(),
        kind: FuncKind::Normal,
        params: vec![],
        return_type: T_VOID,
        locals: vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::temp(1, T_INT),
            LocalDecl::temp(2, T_BOOL),
        ],
        blocks: vec![
            call_block(
                0,
                Callee::Direct { func_id: 1 },
                vec![const_bool(true)],
                1,
                1,
            ),
            call_block(1, Callee::Direct { func_id: 1 }, vec![], 2, 2),
            BasicBlock {
                id: 2,
                statements: vec![],
                terminator: Terminator::Return,
            },
        ],
        span: MirSpan::default(),
    };
    let errors = verify_mir(
        &base_program(vec![caller, target_fn]),
        VerifyOptions::default(),
    );
    for expected in [
        "Direct call to \"fn_1\" arg 0 type mismatch",
        "Direct call to \"fn_1\" dest type mismatch",
        "Direct call to \"fn_1\" expects 1 args, got 0",
    ] {
        assert!(
            has_err(&errors, expected),
            "missing `{expected}` in {errors:?}"
        );
    }
}

#[test]
fn verify_indirect_calls_reject_bad_callee_arity_args_and_dest() {
    let caller = MirFunction {
        id: 0,
        name: "caller".to_string(),
        kind: FuncKind::Normal,
        params: vec![1, 2],
        return_type: T_VOID,
        locals: vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::named(1, "cb", T_FN_INT_TO_BOOL, false),
            LocalDecl::named(2, "cb_ref", T_BORROW_FN, false),
            LocalDecl::temp(3, T_INT),
            LocalDecl::temp(4, T_BOOL),
        ],
        blocks: vec![
            call_block(
                0,
                Callee::Indirect {
                    operand: const_int(0),
                },
                vec![],
                4,
                1,
            ),
            call_block(
                1,
                Callee::Indirect {
                    operand: borrow_local(1),
                },
                vec![const_str("bad")],
                3,
                2,
            ),
            call_block(
                2,
                Callee::Indirect {
                    operand: copy_local(2),
                },
                vec![],
                4,
                3,
            ),
            BasicBlock {
                id: 3,
                statements: vec![],
                terminator: Terminator::Return,
            },
        ],
        span: MirSpan::default(),
    };
    let errors = verify_mir(&base_program(vec![caller]), VerifyOptions::default());
    for expected in [
        "Indirect callee must be Function",
        "Indirect call arg 0 type mismatch",
        "Indirect call dest type mismatch",
        "Indirect call expects 1 args, got 0",
    ] {
        assert!(
            has_err(&errors, expected),
            "missing `{expected}` in {errors:?}"
        );
    }
}

#[test]
fn verify_trait_method_calls_validate_receiver_arity_and_dest_type() {
    let caller = MirFunction {
        id: 0,
        name: "trait_caller".to_string(),
        kind: FuncKind::Normal,
        params: vec![1],
        return_type: T_VOID,
        locals: vec![
            LocalDecl::temp(0, T_VOID),
            LocalDecl::named(1, "obj", T_TRAIT_UNION, false),
            LocalDecl::temp(2, T_INT),
            LocalDecl::temp(3, T_BOOL),
        ],
        blocks: vec![
            call_block(
                0,
                Callee::TraitMethod {
                    trait_def: DEF_TRAIT,
                    method_index: 0,
                },
                vec![copy_local(1)],
                2,
                1,
            ),
            call_block(
                1,
                Callee::TraitMethod {
                    trait_def: DEF_TRAIT,
                    method_index: 1,
                },
                vec![const_int(1), const_int(2)],
                3,
                2,
            ),
            BasicBlock {
                id: 2,
                statements: vec![],
                terminator: Terminator::Return,
            },
        ],
        span: MirSpan::default(),
    };
    let errors = verify_mir(&base_program(vec![caller]), VerifyOptions::default());
    for expected in [
        "TraitMethod Speak.label expects 2 args, got 1",
        "TraitMethod Speak.label dest type mismatch",
        "TraitMethod Speak.tag expects 1 args, got 2",
        "TraitMethod Speak.tag dest type mismatch",
    ] {
        assert!(
            has_err(&errors, expected),
            "missing `{expected}` in {errors:?}"
        );
    }
}
