"""End-to-end stdio JSON-RPC smoke tests for the Sapphire LSP server."""

import json
import os
import subprocess
import sys
import threading
import unittest
from typing import Any

_REPO_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)


def _encode_lsp_message(payload: dict[str, Any]) -> bytes:
  body = json.dumps(payload).encode("utf-8")
  header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
  return header + body


def _read_lsp_message(stream) -> dict[str, Any] | None:
  headers: dict[str, str] = {}
  while True:
    line = stream.readline()
    if not line:
      return None
    if line in (b"\r\n", b"\n"):
      break
    if b":" in line:
      k, v = line.decode("ascii", errors="replace").split(":", 1)
      headers[k.strip().lower()] = v.strip()
  length = int(headers.get("content-length", "0"))
  if length <= 0:
    return None
  body = stream.read(length)
  if not body:
    return None
  return json.loads(body.decode("utf-8"))


class _StdioLspClient:
  """Minimal Content-Length framed JSON-RPC 2.0 client for testing `src.lsp.server`."""

  def __init__(self, proc: subprocess.Popen):
    self.proc = proc
    self.notifications: list[dict[str, Any]] = []
    self._responses: dict[int, dict[str, Any]] = {}
    self._cond = threading.Condition()
    self._closed = False
    self._next_id = 1
    self._reader = threading.Thread(target=self._read_loop, daemon=True)
    self._reader.start()

  def _read_loop(self) -> None:
    try:
      while True:
        msg = _read_lsp_message(self.proc.stdout)
        if msg is None:
          break
        with self._cond:
          if "id" in msg and "method" not in msg:
            self._responses[msg["id"]] = msg
          else:
            self.notifications.append(msg)
          self._cond.notify_all()
    finally:
      with self._cond:
        self._closed = True
        self._cond.notify_all()

  def notify(self, method: str, params: Any = None) -> None:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if params is not None:
      msg["params"] = params
    self.proc.stdin.write(_encode_lsp_message(msg))
    self.proc.stdin.flush()

  def request(self, method: str, params: Any = None, timeout: float = 10.0) -> dict[str, Any]:
    req_id = self._next_id
    self._next_id += 1
    msg: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
      msg["params"] = params
    self.proc.stdin.write(_encode_lsp_message(msg))
    self.proc.stdin.flush()

    with self._cond:
      ok = self._cond.wait_for(
          lambda: req_id in self._responses or self._closed, timeout=timeout
      )
      if not ok or req_id not in self._responses:
        raise TimeoutError(f"Timed out waiting for LSP response to {method} (id={req_id})")
      return self._responses.pop(req_id)

  def wait_for_diagnostics(self, uri: str, min_count: int = 1, timeout: float = 10.0) -> dict[str, Any]:
    def _matching():
      return [
          n for n in self.notifications
          if n.get("method") == "textDocument/publishDiagnostics"
          and n.get("params", {}).get("uri") == uri
      ]

    with self._cond:
      ok = self._cond.wait_for(
          lambda: len(_matching()) >= min_count or self._closed, timeout=timeout
      )
      matches = _matching()
      if not ok or len(matches) < min_count:
        raise TimeoutError(f"Timed out waiting for publishDiagnostics for {uri}")
      return matches[-1]


class TestLspServerStdio(unittest.TestCase):
  """Spawns `python -m src.lsp.server` over stdio and validates JSON-RPC flows."""

  def test_stdio_lifecycle_diagnostics_hover_definition_completion_and_signature(self):
    env = os.environ.copy()
    env["PYTHONPATH"] = _REPO_ROOT + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "sapphire.lsp.server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=_REPO_ROOT,
        env=env,
    )
    client = _StdioLspClient(proc)
    try:
      # 1. Initialize handshake (advertising prepareRename client support)
      init_resp = client.request(
          "initialize",
          {
              "processId": os.getpid(),
              "rootUri": f"file://{_REPO_ROOT}",
              "capabilities": {
                  "textDocument": {"rename": {"prepareSupport": True}}
              },
          },
      )
      caps = init_resp["result"]["capabilities"]
      self.assertTrue(caps.get("hoverProvider"))
      self.assertTrue(caps.get("definitionProvider"))
      self.assertIn("completionProvider", caps)
      self.assertIn("signatureHelpProvider", caps)
      self.assertTrue(caps.get("documentSymbolProvider"))
      self.assertIn("semanticTokensProvider", caps)
      self.assertEqual(caps.get("renameProvider"), {"prepareProvider": True})

      client.notify("initialized", {})

      # 2. didOpen with a UTF-16 surrogate pair emoji before an identifier
      uri = "file:///stdio_smoke.sp"
      source_v1 = "\n".join([
          "struct Counter {",
          "  var value: int;",
          "}",
          "impl Counter {",
          "  var func add(delta: int, label: String): int {",
          "    return self.value + delta;",
          "  }",
          "}",
          "func demo(): int {",
          '  let _emoji = "😀"; var c = Counter { value = 1 };',
          '  return c.add(2, "ok");',
          "}",
      ])
      client.notify(
          "textDocument/didOpen",
          {
              "textDocument": {
                  "uri": uri,
                  "languageId": "sapphire",
                  "version": 1,
                  "text": source_v1,
              }
          },
      )
      diag_msg = client.wait_for_diagnostics(uri, min_count=1)
      self.assertEqual(diag_msg["params"]["diagnostics"], [])

      # 3. Hover on Counter (line 0, col 8)
      hover_resp = client.request(
          "textDocument/hover",
          {
              "textDocument": {"uri": uri},
              "position": {"line": 0, "character": 8},
          },
      )
      self.assertIsNotNone(hover_resp["result"])
      self.assertIn("Counter", hover_resp["result"]["contents"]["value"])

      # 4. Go-to-definition on `c` in `return c.add(...)` -> jumps to UTF-16 col of `var c`
      lines = source_v1.splitlines()
      use_col = lines[10].index("c.add")
      decl_u16_col = (
          len(lines[9][: lines[9].index("c = Counter")].encode("utf-16-le")) // 2
      )
      def_resp = client.request(
          "textDocument/definition",
          {
              "textDocument": {"uri": uri},
              "position": {"line": 10, "character": use_col},
          },
      )
      self.assertIsNotNone(def_resp["result"])
      self.assertEqual(def_resp["result"]["range"]["start"]["line"], 9)
      self.assertEqual(
          def_resp["result"]["range"]["start"]["character"], decl_u16_col
      )

      # 5. Document symbols + prepareRename & rename on emoji UTF-16 line
      sym_resp = client.request(
          "textDocument/documentSymbol",
          {"textDocument": {"uri": uri}},
      )
      sym_names = {s["name"] for s in sym_resp["result"]}
      self.assertIn("Counter", sym_names)
      self.assertIn("demo", sym_names)

      prep_ok = client.request(
          "textDocument/prepareRename",
          {
              "textDocument": {"uri": uri},
              "position": {"line": 9, "character": decl_u16_col},
          },
      )
      self.assertEqual(prep_ok["result"]["placeholder"], "c")
      self.assertEqual(prep_ok["result"]["range"]["start"]["character"], decl_u16_col)

      # Keyword `func` must be rejected by prepareRename
      prep_kw = client.request(
          "textDocument/prepareRename",
          {
              "textDocument": {"uri": uri},
              "position": {"line": 8, "character": 0},
          },
      )
      self.assertIsNone(prep_kw["result"])

      ren_resp = client.request(
          "textDocument/rename",
          {
              "textDocument": {"uri": uri},
              "position": {"line": 10, "character": use_col},
              "newName": "counter",
          },
      )
      ren_edits = ren_resp["result"]["changes"][uri]
      self.assertEqual(len(ren_edits), 2)
      self.assertEqual(ren_edits[0]["range"]["start"]["character"], decl_u16_col)
      self.assertEqual(ren_edits[0]["newText"], "counter")

      # 6. didChange introducing dot-completion & signature-help triggers
      source_v2 = source_v1.replace('return c.add(2, "ok");', "c.\n  c.add(2, ")
      client.notify(
          "textDocument/didChange",
          {
              "textDocument": {"uri": uri, "version": 2},
              "contentChanges": [{"text": source_v2}],
          },
      )
      client.wait_for_diagnostics(uri, min_count=2)

      comp_resp = client.request(
          "textDocument/completion",
          {
              "textDocument": {"uri": uri},
              "position": {"line": 10, "character": 4},
          },
      )
      comp_labels = {item["label"] for item in comp_resp["result"]["items"]}
      self.assertIn("value", comp_labels)
      self.assertIn("add", comp_labels)

      sig_resp = client.request(
          "textDocument/signatureHelp",
          {
              "textDocument": {"uri": uri},
              "position": {"line": 11, "character": 11},
          },
      )
      self.assertIsNotNone(sig_resp["result"])
      self.assertEqual(sig_resp["result"]["activeParameter"], 1)
      self.assertIn(
          "add(delta: int, label: String)",
          sig_resp["result"]["signatures"][0]["label"],
      )

      # 7. Incremental ranged didChange on non-BMP emoji line + semanticTokens + codeAction
      client.notify(
          "textDocument/didChange",
          {
              "textDocument": {"uri": uri, "version": 3},
              "contentChanges": [{"text": source_v1}],
          },
      )
      client.wait_for_diagnostics(uri, min_count=3)

      # Replace `var c = Counter` with `let c = Counter` using ranged incremental edit
      var_line_idx = 9
      var_col_u16 = (
          len(lines[var_line_idx][: lines[var_line_idx].index("var c")].encode("utf-16-le"))
          // 2
      )
      client.notify(
          "textDocument/didChange",
          {
              "textDocument": {"uri": uri, "version": 4},
              "contentChanges": [
                  {
                      "range": {
                          "start": {"line": var_line_idx, "character": var_col_u16},
                          "end": {"line": var_line_idx, "character": var_col_u16 + 3},
                      },
                      "text": "let",
                  }
              ],
          },
      )
      diag_mut = client.wait_for_diagnostics(uri, min_count=4)
      self.assertGreater(len(diag_mut["params"]["diagnostics"]), 0)

      # Request textDocument/codeAction for the immutability diagnostic
      first_diag = diag_mut["params"]["diagnostics"][0]
      ca_resp = client.request(
          "textDocument/codeAction",
          {
              "textDocument": {"uri": uri},
              "range": first_diag["range"],
              "context": {"diagnostics": [first_diag]},
          },
      )
      self.assertIsInstance(ca_resp["result"], list)
      self.assertTrue(
          any("var" in a.get("title", "") for a in ca_resp["result"]),
          ca_resp["result"],
      )

      # Request textDocument/semanticTokens/full
      tok_resp = client.request(
          "textDocument/semanticTokens/full",
          {"textDocument": {"uri": uri}},
      )
      self.assertIsNotNone(tok_resp["result"])
      self.assertGreater(len(tok_resp["result"]["data"]), 0)

      # Cross-file import + didSave + workspace/didChangeWatchedFiles + didClose
      import pathlib
      import tempfile

      with tempfile.TemporaryDirectory() as tmp_dir:
        helper_path = os.path.join(tmp_dir, "helper_mod.sp")
        helper_uri = pathlib.Path(helper_path).as_uri()
        with open(helper_path, "w", encoding="utf-8") as fh:
          fh.write("export { make_num }\nfunc make_num(): int { return 7; }\n")
        caller_path = os.path.join(tmp_dir, "caller.sp")
        caller_uri = pathlib.Path(caller_path).as_uri()
        caller_src = "import helper_mod;\nfunc run(): int { return helper_mod.make_num(); }\n"
        with open(caller_path, "w", encoding="utf-8") as fh:
          fh.write(caller_src)
        client.notify(
            "textDocument/didOpen",
            {
                "textDocument": {
                    "uri": caller_uri,
                    "languageId": "sapphire",
                    "version": 1,
                    "text": caller_src,
                }
            },
        )
        caller_diag = client.wait_for_diagnostics(caller_uri, min_count=1)
        self.assertEqual(caller_diag["params"]["diagnostics"], [])
        xdef_resp = client.request(
            "textDocument/definition",
            {
                "textDocument": {"uri": caller_uri},
                "position": {"line": 1, "character": caller_src.splitlines()[1].index("make_num")},
            },
        )
        self.assertIsNotNone(xdef_resp["result"])
        self.assertTrue(xdef_resp["result"]["uri"].endswith("helper_mod.sp"))

        # Cross-file rename from caller.sp updates both closed helper_mod.sp and open caller.sp
        xren_resp = client.request(
            "textDocument/rename",
            {
                "textDocument": {"uri": caller_uri},
                "position": {"line": 1, "character": caller_src.splitlines()[1].index("make_num")},
                "newName": "build_num",
            },
        )
        xchanges = xren_resp["result"]["changes"]
        self.assertTrue(any(u.endswith("helper_mod.sp") for u in xchanges))
        self.assertTrue(any(u.endswith("caller.sp") for u in xchanges))

        client.notify("textDocument/didSave", {"textDocument": {"uri": caller_uri}})
        client.notify(
            "workspace/didChangeWatchedFiles",
            {"changes": [{"uri": helper_uri, "type": 2}]},
        )
        client.notify("textDocument/didClose", {"textDocument": {"uri": caller_uri}})
      client.notify("textDocument/didClose", {"textDocument": {"uri": uri}})

      # 8. Clean shutdown + exit
      client.request("shutdown")
      client.notify("exit")
      rc = proc.wait(timeout=10)
      self.assertEqual(rc, 0)
    finally:
      if proc.poll() is None:
        proc.kill()
        proc.wait(timeout=5)
      if proc.stdin:
        proc.stdin.close()
      if proc.stdout:
        proc.stdout.close()
      if proc.stderr:
        proc.stderr.close()

  def test_stdio_debounce_coalescing_and_selective_dependents(self):
    import pathlib
    import tempfile

    env = os.environ.copy()
    env["PYTHONPATH"] = _REPO_ROOT + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "sapphire.lsp.server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=_REPO_ROOT,
        env=env,
    )
    client = _StdioLspClient(proc)
    try:
      client.request(
          "initialize",
          {"processId": os.getpid(), "rootUri": f"file://{_REPO_ROOT}", "capabilities": {}},
      )
      client.notify("initialized", {})

      with tempfile.TemporaryDirectory() as tmp_dir:
        dep_path = os.path.join(tmp_dir, "dep.sp")
        caller_path = os.path.join(tmp_dir, "caller.sp")
        unrelated_path = os.path.join(tmp_dir, "unrelated.sp")
        dep_uri = pathlib.Path(dep_path).as_uri()
        caller_uri = pathlib.Path(caller_path).as_uri()
        unrelated_uri = pathlib.Path(unrelated_path).as_uri()

        dep_v1 = "export { val }\nlet val: int = 1;\n"
        caller_src = "import dep;\nfunc use_val(): int { return dep.val; }\n"
        unrelated_src = "func solo(): int { return 99; }\n"

        for path, text in (
            (dep_path, dep_v1),
            (caller_path, caller_src),
            (unrelated_path, unrelated_src),
        ):
          with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

        for doc_uri, text in (
            (dep_uri, dep_v1),
            (caller_uri, caller_src),
            (unrelated_uri, unrelated_src),
        ):
          client.notify(
              "textDocument/didOpen",
              {
                  "textDocument": {
                      "uri": doc_uri,
                      "languageId": "sapphire",
                      "version": 1,
                      "text": text,
                  }
              },
          )
          diag = client.wait_for_diagnostics(doc_uri, min_count=1)
          self.assertEqual(diag["params"]["diagnostics"], [])

        # Fire a rapid burst of edits to dep.sp ending in a breaking type change.
        edits = [
            "export { val }\nlet val: int = 2;\n",
            "export { val }\nlet val: int = 3;\n",
            'export { val }\nlet val: String = "oops";\n',
        ]
        for idx, text in enumerate(edits, start=2):
          client.notify(
              "textDocument/didChange",
              {
                  "textDocument": {"uri": dep_uri, "version": idx},
                  "contentChanges": [{"text": text}],
              },
          )

        # Wait for debounced dep validation and coalesced caller revalidation.
        client.wait_for_diagnostics(dep_uri, min_count=2)
        caller_diag = client.wait_for_diagnostics(caller_uri, min_count=2)
        self.assertGreater(len(caller_diag["params"]["diagnostics"]), 0)

        # Verify burst coalesced (< 1 + len(edits)) and unrelated.sp was untouched.
        dep_diags = [
            n for n in client.notifications
            if n.get("method") == "textDocument/publishDiagnostics"
            and n.get("params", {}).get("uri") == dep_uri
        ]
        unrelated_diags = [
            n for n in client.notifications
            if n.get("method") == "textDocument/publishDiagnostics"
            and n.get("params", {}).get("uri") == unrelated_uri
        ]
        self.assertLess(len(dep_diags), 1 + len(edits))
        self.assertEqual(len(unrelated_diags), 1)

      client.request("shutdown")
      client.notify("exit")
      self.assertEqual(proc.wait(timeout=10), 0)
    finally:
      if proc.poll() is None:
        proc.kill()
        proc.wait(timeout=5)
      if proc.stdin:
        proc.stdin.close()
      if proc.stdout:
        proc.stdout.close()
      if proc.stderr:
        proc.stderr.close()


if __name__ == "__main__":
  unittest.main()
