use std::mem::{align_of, offset_of, size_of};

use crate::array::SpArrayHeader;
use crate::closure::SpClosureEnvHeader;
use crate::map::SpMapHeader;
use crate::proto::SpProtoHeader;
use crate::refs::{SpRefHeader, SpSharedBlock};

use super::*;

#[test]
fn abi_version_is_nonzero() {
    assert_eq!(sp_runtime_abi_version(), SAPPHIRE_RUNTIME_ABI_VERSION);
    assert!(sp_runtime_abi_version() >= 1);
}

#[test]
fn collection_headers_preserve_expected_c_abi_layouts() {
    assert_eq!(size_of::<*const u8>(), 8);
    assert_eq!(align_of::<*const u8>(), 8);

    assert_eq!(size_of::<SpArrayHeader>(), 40);
    assert_eq!(align_of::<SpArrayHeader>(), 8);
    assert_eq!(offset_of!(SpArrayHeader, refcount), 0);
    assert_eq!(offset_of!(SpArrayHeader, len), 8);
    assert_eq!(offset_of!(SpArrayHeader, cap), 16);
    assert_eq!(offset_of!(SpArrayHeader, data), 24);
    assert_eq!(offset_of!(SpArrayHeader, desc), 32);

    assert_eq!(size_of::<SpMapHeader>(), 112);
    assert_eq!(align_of::<SpMapHeader>(), 8);
    assert_eq!(offset_of!(SpMapHeader, live_len), 8);
    assert_eq!(offset_of!(SpMapHeader, entries_used), 16);
    assert_eq!(offset_of!(SpMapHeader, key_desc), 72);
    assert_eq!(offset_of!(SpMapHeader, val_desc), 80);
}

#[test]
fn proto_and_closure_headers_preserve_expected_c_abi_layouts() {
    assert_eq!(size_of::<SpProtoHeader>(), 48);
    assert_eq!(align_of::<SpProtoHeader>(), 8);
    assert_eq!(offset_of!(SpProtoHeader, parent), 0);
    assert_eq!(offset_of!(SpProtoHeader, owning_arena), 8);
    assert_eq!(offset_of!(SpProtoHeader, desc), 16);
    assert_eq!(offset_of!(SpProtoHeader, shadow_mask), 24);
    assert_eq!(offset_of!(SpProtoHeader, shadow_extra), 32);
    assert_eq!(offset_of!(SpProtoHeader, shadow_extra_words), 40);

    assert_eq!(size_of::<SpClosureEnvHeader>(), 16);
    assert_eq!(align_of::<SpClosureEnvHeader>(), 8);
    assert_eq!(offset_of!(SpClosureEnvHeader, refcount), 0);
    assert_eq!(offset_of!(SpClosureEnvHeader, desc), 8);
}

#[test]
fn smart_ref_headers_preserve_expected_c_abi_layouts() {
    assert_eq!(size_of::<SpRefHeader>(), 8);
    assert_eq!(align_of::<SpRefHeader>(), 8);
    assert_eq!(offset_of!(SpRefHeader, desc), 0);

    assert_eq!(size_of::<SpSharedBlock>(), 24);
    assert_eq!(align_of::<SpSharedBlock>(), 8);
    assert_eq!(offset_of!(SpSharedBlock, strong), 0);
    assert_eq!(offset_of!(SpSharedBlock, weak), 8);
    assert_eq!(offset_of!(SpSharedBlock, desc), 16);
}
