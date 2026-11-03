# Remaining acceptance work

The implementation and measured results are recorded in [VALIDATION.md](VALIDATION.md). This checklist covers outstanding verification rather than missing installation packages.

1. Run the native desktop-browser focus/visibility-loss check manually. The in-app automation retains document focus even when its panel is hidden; no real blur stimulus was delivered. Actual key release, tab close and ground/network loss are measured. A05 and full P0/P1 acceptance remain incomplete until this check passes.
2. Physical FC/receiver/Pi commissioning remains separate future work. No hardware flight, electrical setup or physical camera clock/calibration result is inferred from SIM.

Completed SIM evidence includes five fixed-seed precision landings, marker removal/reappearance at 6/3 m, abort at 5 m, three metric follow seeds, native Urban occlusion, verified four-waypoint flight, actual upload timeout/recovery, pause/resume/cancel, virtual RC, GPS/glitch/battery/link faults, owned ground/companion crashes, OS ENOSPC and encoder failure. Reset recreates sensor systems and cancels old tasks; external clock rewind invalidates authority and commissioning through a bounded relay.

The 30-minute 350/700 Hz session passed continuity, queue and all owned-process/encoder memory checks. Its aggregate throughput report remains FAIL and is preserved. The final 250/500 Hz profile has its own flight/visual trials and independent ten-minute FIELD performance report. See the compact summary for measured values and exact results; earlier profile evidence is not silently relabeled.

English installation and operating documentation, the user guide and source are published in the project repository. Core CI and rendered acceptance are separate results.
