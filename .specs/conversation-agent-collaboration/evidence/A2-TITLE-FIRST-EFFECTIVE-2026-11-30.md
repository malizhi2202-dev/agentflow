# A2 first-effective-line title fallback (2026-11-30)

## Result

Fixed a content-derived title edge case. The title normalizer previously selected the first non-whitespace raw line before removing Markdown. For `# ***\n修复登录问题`, normalization erased the first line and returned an empty title, leaving the conversation named `新对话`. It now skips lines that normalize to empty and uses the first effective line. Manual rename behavior and the existing Markdown/link/length rules were not changed.

## Test evidence

RED, before the implementation change:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
  python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_chat_titles.ChatTitleTests.test_title_skips_markdown_only_opening_line -v
```

Result: **failed as expected** — persisted title was `新对话`, expected `修复登录问题`.

GREEN, after the implementation change:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
  python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_chat_titles.ChatTitleTests.test_title_skips_markdown_only_opening_line \
  tests.test_chat_titles.ChatTitleTests.test_title_uses_mutica_first_line_markdown_and_length_rules -v
```

Result: **2/2 passed** on the wrapper's disposable MySQL schema. `python -m py_compile backend/services/chat_service.py backend/tests/test_chat_titles.py` and scoped `git diff --check` both exited 0.

## Files and boundary

- `backend/services/chat_service.py`: select the first non-empty normalized line.
- `backend/tests/test_chat_titles.py`: API regression for a Markdown-only opening line followed by useful Chinese text.
- Existing manual-rename owner/isolation/persistence evidence was reused; the whole title module was not rerun.
- Attachment-only input is not supported by the current chat API (empty content returns 400); concurrent first-message behavior and the rest of A2 remain unassessed. This slice does not sign off A2, T09 or T19.
