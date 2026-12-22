# Chaos tools

Break the engine on purpose, so a crash is found here and not on someone's computer.

| tool | what it does |
|---|---|
| `fuzz_engine.py ENGINE IMAGE...` | calls every engine tool with bad arguments (wrong types, missing, huge, hostile text, random mixes); the engine must stay up and answer, no request may be left waiting |
| `fuzz_files.py ENGINE FILE...` | makes damaged files from good ones (cut off, bytes flipped, noise, headers claiming a huge size, broken sidecars, pipes, link loops, unreadable files) and imports, renders, exports each |
| `chaos_process.py ENGINE IMAGE...` | whole-process failures: killed or frozen mid-work, damaged library, killed over and over, garbage on the protocol, client vanishing, concurrent storm, memory cap, full disk (tmpfs, needs sudo), vanishing and unreadable photos, restart loop |

Each prints what broke and exits non-zero when something did. A crash in the engine leaves a trace in its stderr (the tool
that was running and a stack), which the client keeps in `engine-crash.log` beside the library.

Run them from a scratch folder; they build everything in a temp folder of their own (`TMPDIR`) and remove it.
