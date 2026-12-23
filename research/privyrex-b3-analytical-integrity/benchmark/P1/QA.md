# Local kit validation

Validated against installed Privyrex 0.5.0b3, pandas 2.3.3, Python 3.12.16,
SQLite 3.55.0 on Linux x86_64. Four unit tests passed.
Smoke (seed 17), full (seeds 17, 73, 101) and optional scale (seed 17) all passed.
Each seed passed 12 initial and 12 post-increment SQL result comparisons,
adapter and row checks, and all three negative linkage controls. All positive
incremental runs matched 20 of 20; each negative run matched 0 of 20.
Windows PowerShell wrapper was inspected but not executed here. Reproduce on
your own Windows system before publishing measurements. The local validation
reports are not included as user-generated evidence.
