//! Unit tests for `Ref<T>`, `SharedRef<T>`, and `WeakRef<T>` runtime primitives.

use std::sync::atomic::{AtomicI64, Ordering};

use super::*;
use crate::string::{sp_string_as_str, sp_string_release};
use crate::type_desc::sp_td_int_fmt;

static UNIQUE_REF_DROPS: AtomicI64 = AtomicI64::new(0);
static SHARED_REF_DROPS: AtomicI64 = AtomicI64::new(0);

unsafe extern "C" fn track_unique_i64_drop(ptr: *mut u8) {
    // SAFETY: test passes an initialized `i64` payload.
    let val = unsafe { ptr.cast::<i64>().read_unaligned() };
    UNIQUE_REF_DROPS.fetch_add(val, Ordering::SeqCst);
}

unsafe extern "C" fn track_shared_i64_drop(ptr: *mut u8) {
    // SAFETY: test passes an initialized `i64` payload.
    let val = unsafe { ptr.cast::<i64>().read_unaligned() };
    SHARED_REF_DROPS.fetch_add(val, Ordering::SeqCst);
}

static UNIQUE_I64_DESC: SpTypeDesc = SpTypeDesc {
    elem_size: 8,
    elem_align: 8,
    retain_fn: None,
    release_fn: Some(track_unique_i64_drop),
    eq_fn: None,
    hash_fn: None,
    cmp_fn: None,
    fmt_repr_fn: Some(sp_td_int_fmt),
    fmt_str_fn: Some(sp_td_int_fmt),
};

static SHARED_I64_DESC: SpTypeDesc = SpTypeDesc {
    elem_size: 8,
    elem_align: 8,
    retain_fn: None,
    release_fn: Some(track_shared_i64_drop),
    eq_fn: None,
    hash_fn: None,
    cmp_fn: None,
    fmt_repr_fn: Some(sp_td_int_fmt),
    fmt_str_fn: Some(sp_td_int_fmt),
};

static PLAIN_I64_DESC: SpTypeDesc = SpTypeDesc {
    elem_size: 8,
    elem_align: 8,
    retain_fn: None,
    release_fn: None,
    eq_fn: None,
    hash_fn: None,
    cmp_fn: None,
    fmt_repr_fn: Some(sp_td_int_fmt),
    fmt_str_fn: Some(sp_td_int_fmt),
};

#[test]
fn unique_ref_init_copy_format_and_drop() {
    UNIQUE_REF_DROPS.store(0, Ordering::SeqCst);
    let val: i64 = 21;
    // SAFETY: `val` matches `UNIQUE_I64_DESC`.
    unsafe {
        let r1 = sp_ref_init(&raw const UNIQUE_I64_DESC, (&raw const val).cast::<u8>());
        let r2 = sp_ref_copy(r1);
        sp_ref_data(r2).cast::<i64>().write_unaligned(55);
        assert_eq!(sp_ref_data(r1).cast::<i64>().read_unaligned(), 21);
        assert_eq!(sp_ref_data(r2).cast::<i64>().read_unaligned(), 55);

        let fmt = sp_ref_format(r2);
        assert_eq!(sp_string_as_str(fmt), "55");
        sp_string_release(fmt);

        sp_ref_drop(r1);
        assert_eq!(UNIQUE_REF_DROPS.load(Ordering::SeqCst), 21);
        sp_ref_drop(r2);
        assert_eq!(UNIQUE_REF_DROPS.load(Ordering::SeqCst), 76);
    }
}

#[test]
fn shared_and_weak_ref_lifecycle_promotion_and_expiry() {
    SHARED_REF_DROPS.store(0, Ordering::SeqCst);
    let val: i64 = 42;
    // SAFETY: `val` matches `SHARED_I64_DESC`.
    unsafe {
        let unique = sp_ref_init(&raw const SHARED_I64_DESC, (&raw const val).cast::<u8>());
        let s1 = sp_shared_from_ref(unique);
        // Promoting `Ref` -> `SharedRef` must NOT run payload destructor.
        assert_eq!(SHARED_REF_DROPS.load(Ordering::SeqCst), 0);
        assert_eq!(sp_shared_data(s1).cast::<i64>().read_unaligned(), 42);

        let Some(s2_nn) = ptr::NonNull::new(sp_shared_retain(s1)) else {
            panic!("expected non-null retained SharedRef");
        };
        let s2 = s2_nn.as_ptr();
        let w1 = sp_shared_downgrade(s1);
        let up = sp_weak_upgrade(w1);
        assert!(!up.is_null());
        sp_shared_release(up);

        sp_shared_release(s1);
        assert_eq!(SHARED_REF_DROPS.load(Ordering::SeqCst), 0);

        let fmt = sp_shared_format(s2);
        assert_eq!(sp_string_as_str(fmt), "42");
        sp_string_release(fmt);

        // Dropping final strong ref runs payload destructor immediately even
        // while `w1` keeps the control block alive.
        sp_shared_release(s2);
        assert_eq!(SHARED_REF_DROPS.load(Ordering::SeqCst), 42);
        assert!(sp_weak_upgrade(w1).is_null());

        let wfmt = sp_weak_format(w1);
        assert_eq!(sp_string_as_str(wfmt), "<weak_ref>");
        sp_string_release(wfmt);

        sp_weak_release(w1);
    }
}

#[test]
#[should_panic(expected = "sp_shared_format: null shared ref")]
fn shared_format_rejects_null_pointer() {
    // SAFETY: verifying defensive null panic in `shared_format_checked`.
    unsafe {
        let _ = shared_format_checked(ptr::null());
    }
}

#[test]
#[should_panic(expected = "sp_shared_format: expired shared ref")]
fn shared_format_rejects_expired_control_block() {
    struct WeakGuard(*mut SpSharedBlock);
    impl Drop for WeakGuard {
        fn drop(&mut self) {
            // SAFETY: owns the single weak reference created below.
            unsafe { sp_weak_release(self.0) };
        }
    }
    let val: i64 = 9;
    // SAFETY: `weak` keeps the control block allocated while `strong == 0`;
    // leak is avoided via an RAII guard on unwind.
    unsafe {
        let shared = sp_shared_init(&raw const PLAIN_I64_DESC, (&raw const val).cast::<u8>());
        let weak = sp_shared_downgrade(shared);
        let _guard = WeakGuard(weak);
        sp_shared_release(shared);
        let _ = shared_format_checked(weak);
    }
}

#[test]
#[should_panic(expected = "sp_shared_data: null shared ref")]
fn shared_data_rejects_null_pointer() {
    // SAFETY: verifying defensive null panic in `shared_data_checked`.
    unsafe {
        let _ = shared_data_checked(ptr::null_mut());
    }
}

#[test]
#[should_panic(expected = "sp_ref_format: null ref")]
fn ref_format_rejects_null_pointer() {
    // SAFETY: verifying defensive null panic in `ref_format_checked`.
    unsafe {
        let _ = ref_format_checked(ptr::null());
    }
}

#[test]
#[allow(clippy::cast_ptr_alignment)]
fn ref_deep_copy_invokes_custom_copy_thunk() {
    unsafe extern "C" fn add_one_copy(src: *const u8, dst: *mut u8) {
        // SAFETY: both pointers reference aligned `i64` payloads.
        unsafe {
            let val = src.cast::<i64>().read();
            dst.cast::<i64>().write(val + 1);
        }
    }
    let init_val: i64 = 41;
    // SAFETY: valid descriptor and initialized `i64` payload.
    unsafe {
        let orig = sp_ref_init(&raw const PLAIN_I64_DESC, (&raw const init_val).cast());
        let cloned = sp_ref_deep_copy(orig, Some(add_one_copy));
        assert_eq!(sp_ref_data(cloned).cast::<i64>().read(), 42);
        let shallow = sp_ref_deep_copy(orig, None);
        assert_eq!(sp_ref_data(shallow).cast::<i64>().read(), 41);
        sp_ref_drop(shallow);
        sp_ref_drop(cloned);
        sp_ref_drop(orig);
    }
}

static REF_ELEM_DESC: SpTypeDesc = SpTypeDesc {
    elem_size: std::mem::size_of::<*mut SpRefHeader>() as u64,
    elem_align: std::mem::align_of::<*mut SpRefHeader>() as u64,
    retain_fn: None,
    release_fn: Some(sp_td_ref_release),
    eq_fn: None,
    hash_fn: None,
    cmp_fn: None,
    fmt_repr_fn: Some(sp_td_ref_fmt),
    fmt_str_fn: Some(sp_td_ref_fmt),
};

static SHARED_ELEM_DESC: SpTypeDesc = SpTypeDesc {
    elem_size: std::mem::size_of::<*mut SpSharedBlock>() as u64,
    elem_align: std::mem::align_of::<*mut SpSharedBlock>() as u64,
    retain_fn: Some(sp_td_shared_retain),
    release_fn: Some(sp_td_shared_release),
    eq_fn: None,
    hash_fn: None,
    cmp_fn: None,
    fmt_repr_fn: Some(sp_td_shared_fmt),
    fmt_str_fn: Some(sp_td_shared_fmt),
};

static WEAK_ELEM_DESC: SpTypeDesc = SpTypeDesc {
    elem_size: std::mem::size_of::<*mut SpSharedBlock>() as u64,
    elem_align: std::mem::align_of::<*mut SpSharedBlock>() as u64,
    retain_fn: Some(sp_td_weak_retain),
    release_fn: Some(sp_td_weak_release),
    eq_fn: None,
    hash_fn: None,
    cmp_fn: None,
    fmt_repr_fn: Some(sp_td_weak_fmt),
    fmt_str_fn: Some(sp_td_weak_fmt),
};

static UNFORMATTED_I64_DESC: SpTypeDesc = SpTypeDesc {
    elem_size: 8,
    elem_align: 8,
    retain_fn: None,
    release_fn: None,
    eq_fn: None,
    hash_fn: None,
    cmp_fn: None,
    fmt_repr_fn: None,
    fmt_str_fn: None,
};

#[test]
fn smart_refs_stored_in_arrays_run_td_retain_release_and_fmt_cleanly() {
    use crate::array::{
        sp_array_format, sp_array_new, sp_array_push, sp_array_release, sp_array_retain,
    };

    let v1: i64 = 11;
    let v2: i64 = 22;
    // SAFETY: array descriptors match the smart-ref element handles pushed into each array.
    unsafe {
        let mut ref_arr = sp_array_new(&raw const REF_ELEM_DESC, 1);
        let r1 = sp_ref_init(&raw const PLAIN_I64_DESC, (&raw const v1).cast());
        sp_array_push(&raw mut ref_arr, (&raw const r1).cast(), ptr::null_mut());
        let fmt_r = sp_array_format(ref_arr);
        assert_eq!(sp_string_as_str(fmt_r), "[11]");
        sp_string_release(fmt_r);
        sp_array_release(ref_arr);

        let mut shared_arr = sp_array_new(&raw const SHARED_ELEM_DESC, 1);
        let s1 = sp_shared_init(&raw const PLAIN_I64_DESC, (&raw const v1).cast());
        let s2 = sp_shared_init(&raw const PLAIN_I64_DESC, (&raw const v2).cast());
        sp_array_push(&raw mut shared_arr, (&raw const s1).cast(), ptr::null_mut());
        let mut shared_cow = sp_array_retain(shared_arr);
        sp_array_push(&raw mut shared_cow, (&raw const s2).cast(), ptr::null_mut());
        let fmt_s = sp_array_format(shared_cow);
        assert_eq!(sp_string_as_str(fmt_s), "[11, 22]");
        sp_string_release(fmt_s);

        let mut weak_arr = sp_array_new(&raw const WEAK_ELEM_DESC, 1);
        let w1 = sp_shared_downgrade(s1);
        let w2 = sp_weak_retain(w1);
        sp_array_push(&raw mut weak_arr, (&raw const w1).cast(), ptr::null_mut());
        let mut weak_cow = sp_array_retain(weak_arr);
        sp_array_push(&raw mut weak_cow, (&raw const w2).cast(), ptr::null_mut());
        let fmt_w = sp_array_format(weak_cow);
        assert_eq!(sp_string_as_str(fmt_w), "[<weak_ref>, <weak_ref>]");
        sp_string_release(fmt_w);

        sp_array_release(shared_arr);
        sp_array_release(shared_cow);
        sp_array_release(weak_arr);
        sp_array_release(weak_cow);
    }
}

#[test]
fn ref_null_noops_default_format_and_deep_copy_none_delegate() {
    let val: i64 = 5;
    // SAFETY: null pointers and live handles satisfy each helper's contract.
    unsafe {
        sp_ref_drop(ptr::null_mut());
        assert!(sp_shared_retain(ptr::null_mut()).is_null());
        sp_shared_release(ptr::null_mut());
        assert!(sp_weak_retain(ptr::null_mut()).is_null());
        sp_weak_release(ptr::null_mut());
        assert!(sp_weak_upgrade(ptr::null_mut()).is_null());
        sp_td_ref_release(ptr::null_mut());
        sp_td_shared_retain(ptr::null());
        sp_td_shared_release(ptr::null_mut());
        sp_td_weak_retain(ptr::null());
        sp_td_weak_release(ptr::null_mut());

        let r_unfmt = sp_ref_init(&raw const UNFORMATTED_I64_DESC, (&raw const val).cast());
        let fmt_r = sp_ref_format(r_unfmt);
        assert_eq!(sp_string_as_str(fmt_r), "<ref>");
        sp_string_release(fmt_r);

        let r_cloned = sp_ref_deep_copy(r_unfmt, None);
        let s_unfmt = sp_shared_from_ref(r_cloned);
        let fmt_s = sp_shared_format(s_unfmt);
        assert_eq!(sp_string_as_str(fmt_s), "<shared_ref>");
        sp_string_release(fmt_s);

        sp_ref_drop(r_unfmt);
        sp_shared_release(s_unfmt);
    }
}

#[test]
#[should_panic(expected = "sp_td_ref_fmt: null slot")]
fn td_ref_fmt_rejects_null_slot() {
    // SAFETY: verifying defensive null panic in `td_ref_fmt_checked`.
    unsafe {
        let _ = td_ref_fmt_checked(ptr::null());
    }
}

#[test]
#[should_panic(expected = "sp_td_shared_fmt: null slot")]
fn td_shared_fmt_rejects_null_slot() {
    // SAFETY: verifying defensive null panic in `td_shared_fmt_checked`.
    unsafe {
        let _ = td_shared_fmt_checked(ptr::null());
    }
}
