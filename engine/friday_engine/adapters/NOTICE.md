# Third-party code in friday_engine/adapters

Files ported from the open-skydive repository (MIT License,
Copyright (c) 2026 Freefall contributors (original work) and Open Skydive contributors).
The full MIT text and the Freefall attribution are in the source repository's LICENSE file.
Each ported file carries a header naming its original path.

| FRIDAY file | Original | Change |
|---|---|---|
| killswitch.py | src/openskydive/safety/killswitch.py | Unchanged logic, header added. |
| input_monitor.py | src/openskydive/act/interrupt.py | Windows hook removed. Pure `handle()` logic kept as-is. macOS tap kept, imports deferred. Own-event tag check kept. |
| frames.py | src/openskydive/capture/gate.py, capture/ring.py | Image helpers and ChangeGate kept. FrameRing made synchronous; async waiting removed. Frame type is local. |
| mac_quartz.py | src/openskydive/act/quartz.py | Rewritten to consume FRIDAY Action objects instead of OSEvent. Tag constant and event posting pattern kept. Key table is new. |

Not copied: open-skydive's brain loop, Command DSL, LLM safety judge, element table, and providers.
Reasons are in REUSE_MAP.md. The openSkydive (Apache-2.0) repository contributed no code: its
desktop driver (`computer_use_agent`) is not included in the repository.
