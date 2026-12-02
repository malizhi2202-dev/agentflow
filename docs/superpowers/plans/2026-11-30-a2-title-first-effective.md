# A2 first-effective-line title fallback

- Batch: `A2-TITLE-FIRST-EFFECTIVE-01`
- Timebox: 2026-11-30 00:18–01:30 Asia/Shanghai.
- Contract source: `.specs/conversation-agent-collaboration/DESIGN.md` A2 requires a non-empty conversation to have a useful content-derived title and specifies a safe-summary fallback when automatic derivation cannot produce one.
- Frozen evidence reused: `backend/tests/test_chat_titles.py` already covers first-message title generation, Markdown link cleanup, truncation, owner-only rename and preservation across later messages. Do not rerun that module or unrelated gates.
- Current defect: `_derive_conversation_title` chooses the first non-whitespace raw line before removing Markdown. An opening line such as `# ***` becomes empty after normalization, so the useful second line is ignored and the conversation stays “新对话”.
- Implementation: select the first line that remains non-empty after the existing Markdown normalization. Preserve current first-effective-line behavior, link rendering, 30-character limit and manual-title lock.
- Test-first acceptance: add `ChatTitleTests.test_title_skips_markdown_only_opening_line`, send `# ***\n修复登录问题`, and assert the persisted title is `修复登录问题`. RED is confirmed. For GREEN, run this case with the existing `ChatTitleTests.test_title_uses_mutica_first_line_markdown_and_length_rules` through `scripts/run_backend_mysql_tests.py`; then run `python -m py_compile backend/services/chat_service.py backend/tests/test_chat_titles.py` and `git diff --check`.
- Out of scope: attachment-only messages (the current chat API rejects empty content), concurrent initial messages, full A2 acceptance, T09 and T19.
