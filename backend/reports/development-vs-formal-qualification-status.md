# Kalai development and formal qualification status

| Gate | Development | Formal release |
| --- | --- | --- |
| Authority | Per-user Windows SID and enrolled owner key, plus one signed expiring scope | Machine trust under `HKLM\SOFTWARE\Kalai\ValidationReleaseV1` and separate independently signed approvals |
| Evidence | Automated development assessments | Independent review and acceptance required by the formal workflow |
| Candidate | Sealed and verified offline | Historical parent and integrated candidate verified and preserved |
| Verifier | Mock passed. Live blocked at account eligibility and owner launch | Historical run `kalai-obs-20261222040936` blocked before first dispatch |
| Integrated smoke | Mock endpoint, journal, and History controls passed. Synthetic aggregate failed the ≥85 gate. Live smoke blocked. | Formal acceptance pending qualifying independent live evidence and review |
| Production authorization | Governed by formal release and production controls | Pending existing production gates |

A development signature failed the formal approval check. Both modes draw on the shared provider quota ledger, so authorized live development consumption can reduce capacity available to a later formal execution. The ordinary application uses evaluator v5. Evaluator v7 is pinned within this development scope. [Authorization isolation control](../release/development-v1/test_development.py) · [Development evidence](single-owner-development-validation-report.md) · [Historical formal operator report](autonomous-operator-execution-report.md)
