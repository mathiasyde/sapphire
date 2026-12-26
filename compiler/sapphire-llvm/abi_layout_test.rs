//! Cross-crate C-ABI layout verification between `sapphire-llvm` and `sapphire-runtime`.
//!
//! Parses the exact LLVM struct type strings emitted by `sapphire-llvm` under
//! `LP64` C-ABI alignment rules and asserts field-for-field agreement with
//! `std::mem::size_of`, `align_of`, and `offset_of!` on the real `#[repr(C)]`
//! runtime structs so field reorders or padding drift fail at `cargo test` time.

use std::mem::{align_of, offset_of, size_of};

use sapphire_runtime::closure::SpClosureValue;
use sapphire_runtime::proto::{SpProtoDesc, SpProtoFieldDesc};
use sapphire_runtime::string::SpStringHeader;
use sapphire_runtime::type_desc::SpTypeDesc;

use crate::codegen::closures::{CLOSURE_FIELD_ENV, CLOSURE_FIELD_FN, CLOSURE_VALUE_LLVM_TYPE};
use crate::emitter::{STRING_HEADER_ALIGN, STRING_HEADER_LLVM_FIELDS};
use crate::type_desc::{
    PROTO_DESC_LLVM_TYPE, PROTO_FIELD_DESC_LLVM_TYPE, TYPE_DESC_FIELD_EQ, TYPE_DESC_FIELD_FMT_REPR,
    TYPE_DESC_FIELD_FMT_STR, TYPE_DESC_FIELD_RELEASE, TYPE_DESC_FIELD_RETAIN, TYPE_DESC_LLVM_TYPE,
};

#[derive(Debug, PartialEq, Eq)]
struct ParsedLlvmLayout {
    size: usize,
    align: usize,
    field_offsets: Vec<usize>,
}

const fn align_up(offset: usize, align: usize) -> usize {
    let mask = align - 1;
    (offset + mask) & !mask
}

fn llvm_atom_layout(token: &str) -> Result<(usize, usize), String> {
    match token {
        "i8" => Ok((1, 1)),
        "i16" => Ok((2, 2)),
        "i32" => Ok((4, 4)),
        "i64" | "double" => Ok((8, 8)),
        "ptr" => Ok((size_of::<*const u8>(), align_of::<*const u8>())),
        other => Err(format!("unsupported LLVM struct field token '{other}'")),
    }
}

fn parse_llvm_struct_layout(llvm_struct: &str) -> Result<ParsedLlvmLayout, String> {
    let trimmed = llvm_struct.trim();
    let inner = trimmed
        .strip_prefix('{')
        .and_then(|rest| rest.strip_suffix('}'))
        .ok_or_else(|| format!("expected '{{ ... }}' LLVM struct, got '{llvm_struct}'"))?
        .trim();
    if inner.is_empty() {
        return Ok(ParsedLlvmLayout {
            size: 0,
            align: 1,
            field_offsets: Vec::new(),
        });
    }
    let mut offset = 0_usize;
    let mut max_align = 1_usize;
    let mut field_offsets = Vec::new();
    for raw_field in inner.split(',') {
        let (field_size, field_align) = llvm_atom_layout(raw_field.trim())?;
        offset = align_up(offset, field_align);
        field_offsets.push(offset);
        offset += field_size;
        max_align = max_align.max(field_align);
    }
    Ok(ParsedLlvmLayout {
        size: align_up(offset, max_align),
        align: max_align,
        field_offsets,
    })
}

#[test]
fn sp_type_desc_matches_llvm_layout_and_field_indices() {
    let parsed = parse_llvm_struct_layout(TYPE_DESC_LLVM_TYPE).expect("parse SpTypeDesc");
    assert_eq!(parsed.size, size_of::<SpTypeDesc>());
    assert_eq!(parsed.align, align_of::<SpTypeDesc>());
    assert_eq!(
        parsed.field_offsets,
        vec![
            offset_of!(SpTypeDesc, elem_size),
            offset_of!(SpTypeDesc, elem_align),
            offset_of!(SpTypeDesc, retain_fn),
            offset_of!(SpTypeDesc, release_fn),
            offset_of!(SpTypeDesc, eq_fn),
            offset_of!(SpTypeDesc, hash_fn),
            offset_of!(SpTypeDesc, cmp_fn),
            offset_of!(SpTypeDesc, fmt_repr_fn),
            offset_of!(SpTypeDesc, fmt_str_fn),
        ]
    );
    assert_eq!(
        parsed.field_offsets[TYPE_DESC_FIELD_RETAIN as usize],
        offset_of!(SpTypeDesc, retain_fn)
    );
    assert_eq!(
        parsed.field_offsets[TYPE_DESC_FIELD_RELEASE as usize],
        offset_of!(SpTypeDesc, release_fn)
    );
    assert_eq!(
        parsed.field_offsets[TYPE_DESC_FIELD_EQ as usize],
        offset_of!(SpTypeDesc, eq_fn)
    );
    assert_eq!(
        parsed.field_offsets[TYPE_DESC_FIELD_FMT_REPR as usize],
        offset_of!(SpTypeDesc, fmt_repr_fn)
    );
    assert_eq!(
        parsed.field_offsets[TYPE_DESC_FIELD_FMT_STR as usize],
        offset_of!(SpTypeDesc, fmt_str_fn)
    );
}

#[test]
fn sp_proto_descriptors_match_llvm_layouts() {
    let field_layout =
        parse_llvm_struct_layout(PROTO_FIELD_DESC_LLVM_TYPE).expect("parse SpProtoFieldDesc");
    assert_eq!(field_layout.size, size_of::<SpProtoFieldDesc>());
    assert_eq!(field_layout.align, align_of::<SpProtoFieldDesc>());
    assert_eq!(
        field_layout.field_offsets,
        vec![
            offset_of!(SpProtoFieldDesc, offset),
            offset_of!(SpProtoFieldDesc, type_desc),
        ]
    );

    let desc_layout = parse_llvm_struct_layout(PROTO_DESC_LLVM_TYPE).expect("parse SpProtoDesc");
    assert_eq!(desc_layout.size, size_of::<SpProtoDesc>());
    assert_eq!(desc_layout.align, align_of::<SpProtoDesc>());
    assert_eq!(
        desc_layout.field_offsets,
        vec![
            offset_of!(SpProtoDesc, payload_size),
            offset_of!(SpProtoDesc, payload_align),
            offset_of!(SpProtoDesc, field_count),
            offset_of!(SpProtoDesc, fields),
            offset_of!(SpProtoDesc, has_any_drop),
            offset_of!(SpProtoDesc, user_dtor),
        ]
    );
}

#[test]
fn sp_string_header_and_closure_value_match_llvm_layouts() {
    let str_llvm_type = format!("{{ {STRING_HEADER_LLVM_FIELDS} }}");
    let str_layout = parse_llvm_struct_layout(&str_llvm_type).expect("parse SpStringHeader");
    assert_eq!(str_layout.size, size_of::<SpStringHeader>());
    assert_eq!(str_layout.align, align_of::<SpStringHeader>());
    assert_eq!(STRING_HEADER_ALIGN, align_of::<SpStringHeader>());
    assert_eq!(
        str_layout.field_offsets,
        vec![
            offset_of!(SpStringHeader, refcount),
            offset_of!(SpStringHeader, len),
        ]
    );

    let closure_layout =
        parse_llvm_struct_layout(CLOSURE_VALUE_LLVM_TYPE).expect("parse SpClosureValue");
    assert_eq!(closure_layout.size, size_of::<SpClosureValue>());
    assert_eq!(closure_layout.align, align_of::<SpClosureValue>());
    assert_eq!(
        closure_layout.field_offsets,
        vec![
            offset_of!(SpClosureValue, fn_ptr),
            offset_of!(SpClosureValue, env_ptr),
        ]
    );
    assert_eq!(
        closure_layout.field_offsets[CLOSURE_FIELD_FN as usize],
        offset_of!(SpClosureValue, fn_ptr)
    );
    assert_eq!(
        closure_layout.field_offsets[CLOSURE_FIELD_ENV as usize],
        offset_of!(SpClosureValue, env_ptr)
    );
}

#[test]
fn layout_parser_rejects_malformed_and_detects_drift() {
    assert!(parse_llvm_struct_layout("i64, ptr").is_err());
    assert!(parse_llvm_struct_layout("{ i128 }").is_err());

    let empty = parse_llvm_struct_layout("{}").expect("empty struct");
    assert_eq!(
        empty,
        ParsedLlvmLayout {
            size: 0,
            align: 1,
            field_offsets: Vec::new(),
        }
    );

    let drifted = parse_llvm_struct_layout("{ i64, i64, ptr, i8, ptr }").expect("drifted");
    assert_ne!(drifted.size, size_of::<SpProtoDesc>());
}
