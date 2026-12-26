use std::mem::{align_of, offset_of, size_of};

use super::*;

#[test]
fn abi_version_is_nonzero() {
    assert_eq!(sp_runtime_abi_version(), SAPPHIRE_RUNTIME_ABI_VERSION);
    assert!(sp_runtime_abi_version() >= 1);
}

#[cfg(target_pointer_width = "64")]
#[test]
fn string_and_type_desc_layouts_match_llvm_assumptions() {
    use crate::string::SpStringHeader;
    use crate::type_desc::SpTypeDesc;

    // `emitter.rs` emits immortal `@.spstr.*` globals as `{ i64, i64, [N x i8] }`.
    assert_eq!(size_of::<SpStringHeader>(), 16);
    assert_eq!(align_of::<SpStringHeader>(), 8);
    assert_eq!(offset_of!(SpStringHeader, refcount), 0);
    assert_eq!(offset_of!(SpStringHeader, len), 8);

    // `type_desc.rs` emits `@sp.td.*` as `{ i64, i64, ptr, ptr, ptr, ptr, ptr, ptr, ptr }`.
    assert_eq!(size_of::<SpTypeDesc>(), 72);
    assert_eq!(align_of::<SpTypeDesc>(), 8);
    let expected_offsets = [
        offset_of!(SpTypeDesc, elem_size),
        offset_of!(SpTypeDesc, elem_align),
        offset_of!(SpTypeDesc, retain_fn),
        offset_of!(SpTypeDesc, release_fn),
        offset_of!(SpTypeDesc, eq_fn),
        offset_of!(SpTypeDesc, hash_fn),
        offset_of!(SpTypeDesc, cmp_fn),
        offset_of!(SpTypeDesc, fmt_repr_fn),
        offset_of!(SpTypeDesc, fmt_str_fn),
    ];
    assert_eq!(expected_offsets, [0, 8, 16, 24, 32, 40, 48, 56, 64]);
}

#[cfg(target_pointer_width = "64")]
#[test]
fn proto_and_ref_header_layouts_match_llvm_assumptions() {
    use crate::array::SpArrayHeader;
    use crate::proto::{SpProtoDesc, SpProtoFieldDesc, SpProtoHeader};
    use crate::refs::{SpRefHeader, SpSharedBlock};

    // `type_desc.rs` emits `@sp.pfields.*` as `{ i64, ptr }` and `@sp.pdesc.*` as
    // `{ i64, i64, i64, ptr, i8, ptr }`.
    assert_eq!(size_of::<SpProtoFieldDesc>(), 16);
    assert_eq!(
        [
            offset_of!(SpProtoFieldDesc, offset),
            offset_of!(SpProtoFieldDesc, type_desc),
        ],
        [0, 8]
    );
    assert_eq!(size_of::<SpProtoDesc>(), 48);
    assert_eq!(align_of::<SpProtoDesc>(), 8);
    assert_eq!(
        [
            offset_of!(SpProtoDesc, payload_size),
            offset_of!(SpProtoDesc, payload_align),
            offset_of!(SpProtoDesc, field_count),
            offset_of!(SpProtoDesc, fields),
            offset_of!(SpProtoDesc, has_any_drop),
            offset_of!(SpProtoDesc, user_dtor),
        ],
        [0, 8, 16, 24, 32, 40]
    );

    // Opaque runtime headers stay naturally 8-byte aligned across x86_64 and ARM64.
    assert_eq!(size_of::<SpProtoHeader>(), 48);
    assert_eq!(align_of::<SpProtoHeader>(), 8);
    assert_eq!(size_of::<SpArrayHeader>(), 40);
    assert_eq!(align_of::<SpArrayHeader>(), 8);
    assert_eq!(size_of::<SpRefHeader>(), 8);
    assert_eq!(size_of::<SpSharedBlock>(), 24);
    assert_eq!(
        [
            offset_of!(SpSharedBlock, strong),
            offset_of!(SpSharedBlock, weak),
            offset_of!(SpSharedBlock, desc),
        ],
        [0, 8, 16]
    );
}

#[cfg(target_pointer_width = "64")]
#[test]
fn collection_and_closure_headers_preserve_expected_c_abi_layouts() {
    use crate::array::SpArrayHeader;
    use crate::closure::SpClosureEnvHeader;
    use crate::map::SpMapHeader;

    assert_eq!(
        [
            offset_of!(SpArrayHeader, refcount),
            offset_of!(SpArrayHeader, len),
            offset_of!(SpArrayHeader, cap),
            offset_of!(SpArrayHeader, data),
            offset_of!(SpArrayHeader, desc),
        ],
        [0, 8, 16, 24, 32]
    );

    assert_eq!(size_of::<SpMapHeader>(), 112);
    assert_eq!(align_of::<SpMapHeader>(), 8);
    assert_eq!(
        [
            offset_of!(SpMapHeader, live_len),
            offset_of!(SpMapHeader, entries_used),
            offset_of!(SpMapHeader, key_desc),
            offset_of!(SpMapHeader, val_desc),
        ],
        [8, 16, 72, 80]
    );

    assert_eq!(size_of::<SpClosureEnvHeader>(), 16);
    assert_eq!(align_of::<SpClosureEnvHeader>(), 8);
    assert_eq!(
        [
            offset_of!(SpClosureEnvHeader, refcount),
            offset_of!(SpClosureEnvHeader, desc),
        ],
        [0, 8]
    );
}
