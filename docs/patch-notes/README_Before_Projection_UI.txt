StudyWise — Before Projection UI update (V6.1)
Prerequisite: StudyWise_What_If_Calendar_Comparison_V6.zip installed.
Extract this ZIP into the StudyWise project root, not a new subfolder.
Back up app and tests before overwriting. Restart Flask and refresh the browser.

Only the ordinary What-if results template and the new baseline partial, scoped CSS,
local JavaScript and isolated tests are included. Premium recommendation review retains
its old baseline calendar. The baseline panel is collapsed by default; its timeline
is readable without JS. Summary counts are based on all saved baseline blocks; daily
totals and day overview bars follow the active filters. Bars use a shared visible-day
focus-minute scale. Actual reserve blocks, if present, are displayed; no new reserve
blocks are created. Capacity remains in the existing time summary. Nothing is applied
to a real calendar, and no backend routes, database or scheduling algorithms are changed.

Targeted tests (PowerShell, project root):
.\.venv\Scripts\python.exe -m pytest --noconftest tests/browser/test_what_if_ui_v4.py tests/browser/test_ui_simulator_workspace.py tests/browser/test_what_if_comparison_ui_v6.py tests/browser/test_what_if_before_projection_ui.py -q -x
35 tests passed on the reconstructed V6 source in isolation. Chromium checks at 1440px
and 390px used synthetic saved result fixtures. Live Flask/MySQL validation remains local.
