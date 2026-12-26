use sapphire_mir::MirProgram;

use super::*;

#[test]
fn emits_module_header_with_optional_triple() {
    let emitter = TextLlvmEmitter {
        target_triple: Some("x86_64-unknown-linux-gnu".to_string()),
        emit_test_harness: false,
    };
    let ir = emitter
        .emit_module(&MirProgram::default(), "demo")
        .expect("emit module");
    assert!(ir.contains("; ModuleID = \"demo\""));
    assert!(ir.contains("target triple = \"x86_64-unknown-linux-gnu\""));
    crate::verify_test_util::assert_valid_llvm_ir(&ir);
}

#[test]
fn llvm_ir_verifier_rejects_broken_dominance_and_type_mismatch() {
    let broken_dominance = "\
define i32 @bad_dom(i1 %cond) {
entry:
  br i1 %cond, label %then, label %merge
then:
  %x = add i32 1, 2
  br label %merge
merge:
  ret i32 %x
}
";
    let dom_err = crate::verify_test_util::verify_llvm_ir(broken_dominance)
        .expect_err("expected verifier to reject non-dominating SSA use");
    assert!(
        dom_err.contains("dominate"),
        "expected dominance diagnostic, got:\n{dom_err}"
    );

    let broken_type = "define i32 @bad_ret() {\nentry:\n  ret i64 0\n}\n";
    assert!(
        crate::verify_test_util::verify_llvm_ir(broken_type).is_err(),
        "expected verifier to reject return type mismatch"
    );
}
