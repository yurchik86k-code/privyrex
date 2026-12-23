# Preparation QA

- Exact installed Privyrex 0.5.0b3: used for offline tests.
- Python compile: PASS.
- Offline unit tests: 3/3 PASS, including an end-to-end in-memory simulation
  of all three steps with the actual records adapter, replay denial and 36
  SQL comparisons against SQLite. This is not native database evidence.
- Partition coverage checked for smoke, full (three seeds) and scale.
- P2 Docker runner and fixture reused without modification; P2 live tests
  had passed on the user's Windows system. P3 native execution not tested
  in authoring environment because Docker is unavailable here.
