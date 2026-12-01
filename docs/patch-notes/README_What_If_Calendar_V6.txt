StudyWise — What-if Calendar Comparison V6
==========================================
Prerequisite: What-if simulation-only V5 and V5.1 storage fix already installed.
The saved simulations popup and the main Academic Calendar V6 are independent; this patch does not replace them.

1. Stop Flask and back up app and tests.
2. Extract the ZIP into the StudyWise project root, overwriting only the included files.
3. Run the focused tests (no database needed):
   .\.venv\Scripts\python.exe -m pytest --noconftest tests/browser/test_what_if_ui_v4.py tests/browser/test_ui_simulator_workspace.py tests/browser/test_what_if_comparison_ui_v6.py -q -x
4. Start: .\.venv\Scripts\python.exe run.py
5. Open /what-if/, choose a saved comparison or generate a simulation. Refresh once (Ctrl+F5).

Manual check: compare dates, switch views, use all filters, locate a moved block, open the real calendar separately and verify its approved version has not changed. Older snapshots are labelled when stale.

This patch updates the saved results template only, plus a new Jinja partial, scoped CSS, local JavaScript and six isolated tests. It uses the actual saved approved and simulated block data. It never applies scenarios, changes tasks or starts study sessions. It leaves recommendation approval and the existing V5.1 storage fix untouched. Before projection is still available separately. Existing comparison data contains future study and break sessions; reserve capacity remains a time-summary value (no fabricated reserve blocks). Matched moves use existing server pairing; other added/removed counts exclude these pairs. Change list shows paired endpoints even if one lies outside the selected filter. Day overview uses a shared scale and reports filtered study minutes only. If JS is disabled the server-rendered side-by-side calendar remains readable. No extra packages or database migrations are required.

Verified locally: 30 isolated template/placement tests (24 existing + 6 new); Chromium interactions and 12 viewport/view combinations using synthetic server-shaped fixtures. Not tested against the live Flask/MySQL database. The Google Sites URL was unavailable; the supplied TSX was used as the visual reference. Demo scheduling engine and Apply controls were intentionally omitted.
