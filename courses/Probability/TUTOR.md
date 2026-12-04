# Probability

## Where things are

- The book is Ross; chapters.tsv lists its chapters. Each is chapters/chNN-slug/: reading/ holds the excerpt and lectures/ the professor's module slides, both out of git, and notes/ the tracked write-up.
- homework/hwNN/ is one assignment, numbered by assignment rather than chapter, since assignments cut across chapters. assignment/ holds the sheet as distributed, out of git, so read it off disk; hwNN.tex holds the typeset solutions.
- exams/exam1-practice/ holds the practice exam, its key and the cheat sheet; homework/exam1-practice/ holds the owner's worked answers.
- Every unit has handwritten/ for the owner's pages. latex/ holds the shared macros.

## Now

hw06, Homework VI on Chapter 9 (Reliability Theory): one problem, parts (a)-(h) in sheet order. Sheet: homework/hw06/assignment/Prob.Homework6.pdf (out of git). Set: homework/hw06/hw06.tex, label `1`. Notebook: sessions/20261204-082623/uploads/reliability_explorer.HW-VI.nb.

System is A in series with B. A is two series pairs {1,2} and {3,4} in parallel. B is the bridge with edges 5=s-a, 6=a-t, 7=s-b, 8=b-t, 9=a-b.

(a) and (b) are both complete and written into label 1 from t0008-r1; both PDFs built. Path sets: {1,2,7,8}, {1,2,5,6}, {1,2,5,8,9}, {1,2,6,7,9} and {3,4,7,8}, {3,4,5,6}, {3,4,5,8,9}, {3,4,6,7,9}. Cut sets: A's {1,3},{1,4},{2,3},{2,4} plus B's {5,7},{6,8},{5,8,9},{6,7,9}; series means the system's are exactly these eight. t0008-r1 gave B's cleaned list correctly.

On (c): card 0009 asks for phi_A(p), subsystem A's reliability, left as a product. Plan for (c): phi = phi_A * phi_B by series and independence; phi_A = 1 - (1-p1 p2)(1-p3 p4), their step; then phi_B for the bridge; I draw the plot once the formula is fixed. Do not hand them the bridge formula.

## Open decisions

- Homework VI part (g) prints $p(t)=\lambda e^{-\lambda t}$. That gives $p(0)=0.01$ and decreases, so $r(p(t))$ stays far below $1/2$ and (h) has no solution. Likely intended $e^{-\lambda t}$. Confirm when reaching (g) rather than silently changing the sheet.

## Done recently

Problem 1(b) closed at card 0009 and written into label 1 with (a) from t0008-r1 (handwritten/hw06-1.png); both PDFs built. Problem 1(a) closed and written up from t0005-r1. Problem 76 closed at card 0031, written up from t0002-r22 (handwritten/hw04-76.png). Problem 60 closed at card 0027: the system was theirs, the solving was arithmetic at their request, both parts in the SOLUTION 60 region; page t0002-r19 is handwritten/hw04-60b.png, and the part (a) page t0002-r17 is handwritten/hw04-60.png. Problem 52 closed at card 0021. Exercise 34 transcribed in full at card 0017; exercise 14 from t0002-r5, and its region keeps the four TikZ diagrams credited to DeepSeek. 5.2 closed at card 0005, written up from t0003-r3 (handwritten/hw05-5.2.png). 5.1 was written up from t0003-r1 (handwritten/hw05-5.1.png).
