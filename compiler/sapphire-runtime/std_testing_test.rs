//! Miri-verified unit tests for `std_testing` failure accumulation and formatting.

use std::ptr;
use std::sync::Mutex;

use super::*;
use crate::string::{sp_string_new_from_str, sp_string_release};

static STD_TESTING_LOCK: Mutex<()> = Mutex::new(());

#[test]
fn normalize_fail_message_handles_null_empty_and_non_empty_strings() {
    let empty = sp_string_new_from_str("");
    let detail = sp_string_new_from_str("expected 2 == 3");
    // SAFETY: `empty` and `detail` are live `SpStringHeader`s.
    unsafe {
        assert_eq!(
            normalize_fail_message(ptr::null(), "test failed"),
            "test failed"
        );
        assert_eq!(normalize_fail_message(empty, "test failed"), "test failed");
        assert_eq!(
            normalize_fail_message(detail, "test failed"),
            "expected 2 == 3"
        );
        sp_string_release(empty);
        sp_string_release(detail);
    }
}

#[test]
fn resolve_test_name_and_format_failure_summary_match_expected_text() {
    // SAFETY: C string literal is valid NUL-terminated UTF-8; invalid byte slice is NUL-terminated.
    unsafe {
        assert_eq!(resolve_test_name(ptr::null()), "<test>");
        assert_eq!(
            resolve_test_name(c"math_smoke_test".as_ptr()),
            "math_smoke_test"
        );
        let invalid_utf8: [u8; 3] = [0xFF, 0xFE, 0];
        assert_eq!(
            resolve_test_name(invalid_utf8.as_ptr().cast::<c_char>()),
            "<test>"
        );
    }
    let summary = format_failure_summary("suite", &["first".to_string(), "second".to_string()]);
    assert_eq!(
        summary,
        "test 'suite' recorded 2 failed expectation(s): first; second"
    );
}

#[test]
fn record_reset_take_and_check_failures_pass_path_work_under_miri() {
    let _serial = STD_TESTING_LOCK.lock().unwrap();
    sp_testing_reset();
    // SAFETY: null and valid C strings satisfy `sp_testing_check_failures`.
    unsafe {
        sp_testing_check_failures(ptr::null());
        sp_testing_check_failures(c"clean_test".as_ptr());
    }

    let empty = sp_string_new_from_str("");
    let custom = sp_string_new_from_str("x != y");
    // SAFETY: `empty` and `custom` are live `SpStringHeader`s.
    unsafe {
        sp_testing_record_failure(ptr::null());
        sp_testing_record_failure(empty);
        sp_testing_record_failure(custom);
        sp_string_release(empty);
        sp_string_release(custom);
    }

    let recorded = take_recorded_failures();
    assert_eq!(
        recorded,
        vec![
            "expectation failed".to_string(),
            "expectation failed".to_string(),
            "x != y".to_string(),
        ]
    );
    assert_eq!(take_recorded_failures(), Vec::<String>::new());

    // Verify `sp_testing_reset` clears accumulated failures.
    // SAFETY: null `SpStringHeader` is explicitly supported.
    unsafe { sp_testing_record_failure(ptr::null()) };
    sp_testing_reset();
    assert_eq!(take_recorded_failures(), Vec::<String>::new());
}
