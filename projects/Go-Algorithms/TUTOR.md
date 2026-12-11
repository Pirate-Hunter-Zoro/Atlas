# Go Algorithms

## Where things are

`RULES.md` is the coaching contract. `QUESTS.md` holds the topics. `go.mod`: module `github.com/Pirate-Hunter-Zoro/Atlas/projects/Go-Algorithms`, `go 1.27.4`. The dynamic array lives at `ds/dynamicarray/dynamicarray.go`, package `dynamicarray`: `New`, `Len`, `Set`, `At`, `Cap`, `Append`, over `T any`. `ds/dynamicarray/dynamicarray_test.go` holds only `BenchmarkAppend` — no `Test` function yet. `gofmt -l`, `go build ./...` and `go vet ./...` are clean; `go test ./...` reports "no tests to run". No `scripts/check.sh` or `tutorboard.json` check exists yet.

## Now

Dynamic array, generic. `Cap` and `Append` are correct; the append trace gives Len/Cap/values 1/2/[1] through 7/14/[1..7]; amortized $O(n)$ is agreed at 3 units/element (append-cost problem). Benchmark closed: 1000→8000 doubles total time, per-append flat, allocs +1 per doubling; card 0018.

Exercise dynamic-array-tests (cards 0019, 0020). The owner wrote `TestAppend` in `ds/dynamicarray/dynamicarray_test.go`: case slice with `name string` and `next int`, seven cases ("first".."seventh", values 0,1,2,3,4,6,9), and a filled body that appends once and asserts the last `At` equals `next`. `go test -run TestAppend -v ./...` prints seven passing subtests. Two deviations remain from the stated exercise: the field is a value, not an append count (and the counts are not the trace's 0..7), and `New[int]()` is declared once above the loop, so subtests are not isolated.

Card 0020 corrects isolation only: move `New[int]()` inside the `t.Run` closure so each subtest starts at `Len` 0. Later rungs: make the field an append count, append that many times, assert `Len()` equals it; then `Cap` assertions, `At`/`Set` cases, invariant checker, shared suite. Topic completes per RULES.md only when tests are green, correctness and cost argued, measurement agrees, and a later algorithm uses the structure.

Standing instruction from the owner, 2026-11-19: no prediction questions, ever. State the expectation, then measure. Holds until he reopens it.

## Open decisions

- Constraint: the dynamic array uses `T any`, because nothing compares. The `cmp.Ordered` versus comparison-function choice stays open for ordered structures later.
- Topic after graphs: the owner's choice.

## Done recently
