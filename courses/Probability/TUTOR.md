# Probability

## Where things are

- The book is Ross; chapters.tsv lists its chapters. Each is chapters/chNN-slug/: reading/ holds the excerpt and lectures/ the professor's module slides, both out of git, and notes/ the tracked write-up.
- homework/hwNN/ is one assignment, numbered by assignment rather than chapter, since assignments cut across chapters. assignment/ holds the sheet as distributed, out of git, so read it off disk; hwNN.tex holds the typeset solutions.
- exams/exam1-practice/ holds the practice exam, its key and the cheat sheet; homework/exam1-practice/ holds the owner's worked answers.
- Every unit has handwritten/ for the owner's pages. latex/ holds the shared macros.

## Now

hw06, Homework VI on Chapter 9 (Reliability Theory): one problem, parts (a)-(h) in sheet order. Sheet: homework/hw06/assignment/Prob.Homework6.pdf (out of git). Set: homework/hw06/hw06.tex, label `1`. Notebook: sessions/20261204-082623/uploads/reliability_explorer.HW-VI.nb.

System is A in series with B. A is two series pairs {1,2} and {3,4} in parallel. B is the bridge with edges 5=s-a, 6=a-t, 7=s-b, 8=b-t, 9=a-b.

(a)-(d) complete and written into label 1; accessible and formal PDFs both build. (c) and the (d) assembly were mine at their direction; pieces and (a),(b) theirs. (c) plot is inline TikZ (51 points).

(d): root of r(p)=.99 is p≈0.95882, so every p in (0.95882,1] keeps failure under .01; r(0.96)=0.99056. Written into (d) with the FindRoot code.

(e) Esary–Proschan bounds of book eq. 9.13 at constant p. At card 0020 they wrote the bound pair correctly and asked for the set sizes. I gave the counts (verified by enumeration): path sets eight, four of size 4 and four of size 5; cut sets eight, six of size 2 and two of size 3. Re-posed writing the upper bound 1 - prod(1 - p^{|A_i|}) as 1 minus a product of two powers. Awaiting that product, then the lower bound from the cut sets; parts 1(f)-(h) remain.

## Open decisions

- Homework VI part (g) prints $p(t)=\lambda e^{-\lambda t}$. That gives $p(0)=0.01$ and decreases, so $r(p(t))$ stays far below $1/2$ and (h) has no solution. Likely intended $e^{-\lambda t}$. Confirm when reaching (g) rather than silently changing the sheet.

## Open decisions

- Homework VI part (g) prints $p(t)=\lambda e^{-\lambda t}$. That gives $p(0)=0.01$ and decreases, so $r(p(t))$ stays far below $1/2$ and (h) has no solution. Likely intended $e^{-\lambda t}$. Confirm when reaching (g) rather than silently changing the sheet.

## Done recently

Problem 1(d) closed at card 0018: they chose Mathematica, the root of r(p)=.99 is p≈0.95882, p in (0.95882,1] suffices, r(0.96)=0.99056; written into label 1 at their "write it up", page t0017-r1 now filed as handwritten/hw06-1.png. Both PDFs built.

Problem 1(c) closed at card 0015 and written into label 1 with (a),(b); the assembly was delegated to me at t0015, so it is mine at their direction. Problem 1(b) closed at card 0009 and written into label 1 with (a) from t0008-r1. Problem 1(a) closed and written up from t0005-r1. Problem 76 closed at card 0031, written up from t0002-r22 (handwritten/hw04-76.png). Problem 60 closed at card 0027: the system was theirs, the solving was arithmetic at their request, both parts in the SOLUTION 60 region; page t0002-r19 is handwritten/hw04-60b.png, and the part (a) page t0002-r17 is handwritten/hw04-60.png. Problem 52 closed at card 0021. Exercise 34 transcribed in full at card 0017; exercise 14 from t0002-r5, and its region keeps the four TikZ diagrams credited to DeepSeek. 5.2 closed at card 0005, written up from t0003-r3 (handwritten/hw05-5.2.png). 5.1 was written up from t0003-r1 (handwritten/hw05-5.1.png).
