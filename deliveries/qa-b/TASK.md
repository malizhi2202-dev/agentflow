# Bounded standalone tasks
User explicitly approved automatic implementation/execution in this directory. auto records user authorization, not an expert vote.
<task>
<id>BACKEND</id><name>Real CLI multi-agent backend</name>
<read_files>.specs/qa/DESIGN.md, backend/**</read_files>
<write_files>backend/**, README.md</write_files>
<action>Implement actual Codex CLI role analyses and synthesis with timeout, error handling, health and ask endpoints. No mock or deterministic answers. Keep read-only inference sandbox and credentials private.</action>
<verify>Compile backend; start uvicorn 8102; health and actual question return real roles and final answer.</verify>
<done>Working real inference backend and documented commands.</done><auto>true</auto>
</task>
<task>
<id>FRONTEND</id><name>Real React QA frontend</name>
<read_files>.specs/qa/DESIGN.md, .specs/qa/UI-DESIGN.md, src/**</read_files>
<write_files>src/**, index.html, package.json, package-lock.json, vite.config.*, README.md</write_files>
<action>Implement UI design, real /api/ask integration and proxy to 8102; loading, errors, role outputs and final answer.</action>
<verify>npm run build; preview 4182; submit actual question.</verify>
<done>Build succeeds and real QA works.</done><auto>true</auto>
</task>
<task>
<id>TEST</id><name>Real startup and QA verification</name>
<read_files>.specs/qa/DESIGN.md, project code</read_files>
<write_files>tests/**, TEST-RESULTS.md, README.md</write_files>
<action>Start actual backend and frontend; test health and real QA, report exact evidence and failures.</action>
<verify>Backend 8102, frontend 4182; real independent role answers and synthesis.</verify>
<done>Document actual results; no fabricated pass.</done><auto>true</auto>
</task>
