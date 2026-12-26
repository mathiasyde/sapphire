use std::os::raw::c_char;
use std::ptr;

use super::{decode_panic_bytes, decode_panic_cstr, format_panic_message, write_panic_message};

#[test]
fn formats_canonical_sapphire_panic_prefix() {
    assert_eq!(
        format_panic_message("index out of bounds"),
        "Sapphire panic: index out of bounds\n"
    );
    assert_eq!(format_panic_message(""), "Sapphire panic: \n");
}

#[test]
fn writes_and_decodes_panic_messages_from_bytes_and_cstrs() {
    let mut buf = Vec::new();
    write_panic_message(&mut buf, "division by zero");
    assert_eq!(buf, b"Sapphire panic: division by zero\n");

    let valid = b"bad index";
    let lossy = [b'a', 0xFF, b'b'];
    let lossy_cstr: [u8; 4] = [b'x', 0xFE, b'y', 0];
    // SAFETY: slices and C strings are valid for their stated lengths / NUL-termination.
    unsafe {
        assert_eq!(decode_panic_bytes(ptr::null(), 5), "runtime error");
        assert_eq!(decode_panic_bytes(valid.as_ptr(), 0), "runtime error");
        assert_eq!(
            decode_panic_bytes(valid.as_ptr(), valid.len() as u64),
            "bad index"
        );
        assert_eq!(
            decode_panic_bytes(lossy.as_ptr(), lossy.len() as u64),
            "a\u{FFFD}b"
        );

        assert_eq!(decode_panic_cstr(ptr::null()), "runtime error");
        assert_eq!(decode_panic_cstr(c"cstr boom".as_ptr()), "cstr boom");
        assert_eq!(
            decode_panic_cstr(lossy_cstr.as_ptr().cast::<c_char>()),
            "x\u{FFFD}y"
        );
    }
}
