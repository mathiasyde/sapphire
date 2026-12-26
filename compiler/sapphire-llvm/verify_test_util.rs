//! Test-only LLVM IR verification helper for `sapphire-llvm` unit tests.
//!
//! Runs LLVM's IR `Verifier` pass on generated `.ll` text via
//! `opt -passes=verify -disable-output` (if installed) or
//! `clang -x ir -Wno-override-module -Xclang -llvm-verify-each`.

use std::env;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

fn find_opt_binary() -> Option<PathBuf> {
    if let Ok(override_path) = env::var("SAPPHIRE_OPT") {
        let trimmed = override_path.trim();
        if !trimmed.is_empty() {
            return Some(PathBuf::from(trimmed));
        }
    }
    let path_var = env::var_os("PATH")?;
    let exe_name = if cfg!(windows) { "opt.exe" } else { "opt" };
    env::split_paths(&path_var)
        .map(|dir| dir.join(exe_name))
        .find(|candidate| candidate.is_file())
}

/// Runs LLVM's IR verifier on `ir`, returning `Err(stderr)` if malformed.
pub(crate) fn verify_llvm_ir(ir: &str) -> Result<(), String> {
    let null_sink = if cfg!(windows) { "NUL" } else { "/dev/null" };
    let (program, args): (PathBuf, Vec<&str>) = if let Some(opt_bin) = find_opt_binary() {
        (opt_bin, vec!["-passes=verify", "-disable-output", "-"])
    } else {
        let clang_bin = env::var("SAPPHIRE_CLANG").unwrap_or_else(|_| "clang".to_string());
        (
            PathBuf::from(clang_bin),
            vec![
                "-x",
                "ir",
                "-Wno-override-module",
                "-Xclang",
                "-llvm-verify-each",
                "-emit-llvm",
                "-S",
                "-o",
                null_sink,
                "-",
            ],
        )
    };

    let mut child = Command::new(&program)
        .args(&args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("failed to spawn {}: {error}", program.display()))?;

    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(ir.as_bytes());
    }

    let output = child
        .wait_with_output()
        .map_err(|error| format!("failed to wait for {}: {error}", program.display()))?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).into_owned());
    }
    Ok(())
}

/// Asserts that `ir` passes LLVM's IR parser and `Verifier` pass.
pub(crate) fn assert_valid_llvm_ir(ir: &str) {
    if let Err(stderr) = verify_llvm_ir(ir) {
        panic!("LLVM IR verification failed:\n{stderr}\n--- IR ---\n{ir}");
    }
}
