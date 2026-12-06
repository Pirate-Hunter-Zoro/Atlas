# Probability

## Where things are

- The book is Ross; chapters.tsv lists its chapters. Each is chapters/chNN-slug/: reading/ holds the excerpt and lectures/ the professor's module slides, both out of git, and notes/ the tracked write-up.
- homework/hwNN/ is one assignment, numbered by assignment rather than chapter, since assignments cut across chapters. assignment/ holds the sheet as distributed, out of git, so read it off disk; hwNN.tex holds the typeset solutions.
- exams/exam1-practice/ holds the practice exam, its key and the cheat sheet; homework/exam1-practice/ holds the owner's worked answers.
- Every unit has handwritten/ for the owner's pages. latex/ holds the shared macros.

## Now

hw06, Homework VI on Chapter 9 (Reliability Theory): one problem, parts (a)-(h), sheet: homework/hw06/assignment/Prob.Homework6.pdf (out of git); set: homework/hw06/hw06.tex, label `1`.

Complete: (a)-(h) all written into label 1; both PDFs build (last ok 18:39:30). They corrected the sheet's literal p(t)=λe^{-λt} to the reliability p(t)=e^{-.01t}. (a)-(f) theirs plus my computation as before. (g): my plot r(p(t)), PNG at results/hw06/rpt.png, embedded in the tex by ../../results/hw06/rpt.png. (h): closed by me on their direction "just find the root for me" — p≈0.655317, t≈42.264, with the Mathematica FindRoot call in the write-up. Card 0024 reports it. Problem 1 is done; the whole sheet is closed.

## Open decisions

None open. Problem 1 is complete: all of (a)-(h) are written into label 1 and both PDFs build. The (h) values p≈0.655317 and t≈42.264 are now public in the write-up on their direction.

## Done recently

Card 0024 closes (h) with the root p≈0.655317 and time t≈42.264. They asked for the Mathematica root-solver code in the write-up, so the (g) plot and the (h) FindRoot call were written into label 1; both PDFs rebuilt ok 18:39:30. handwritten/hw06-1.png was auto-filled with the 0022 note page, then re-filed to t0019-r1, the real worked page. Problem 1 done.
