# Probability

## Where things are

- The book is Ross; chapters.tsv lists its chapters. Each is chapters/chNN-slug/: reading/ holds the excerpt and lectures/ the professor's module slides, both out of git, and notes/ the tracked write-up.
- homework/hwNN/ is one assignment, numbered by assignment rather than chapter, since assignments cut across chapters. assignment/ holds the sheet as distributed, out of git, so read it off disk; hwNN.tex holds the typeset solutions.
- exams/exam1-practice/ holds the practice exam, its key and the cheat sheet; homework/exam1-practice/ holds the owner's worked answers.
- Every unit has handwritten/ for the owner's pages. latex/ holds the shared macros.

## Now

hw06, Homework VI on Chapter 9 (Reliability Theory): one problem, parts (a)-(h) in sheet order. Sheet: homework/hw06/assignment/Prob.Homework6.pdf (out of git). Set: homework/hw06/hw06.tex, label `1`. Notebook: sessions/20261204-082623/uploads/reliability_explorer.HW-VI.nb.

System is A in series with B. A is two series pairs {1,2} and {3,4} in parallel. B is the bridge with edges 5=s-a, 6=a-t, 7=s-b, 8=b-t, 9=a-b.

(a), (b) complete and written into label 1 (both PDFs built). Still on (c). phi_A = 1-(1-p1p2)(1-p3p4) correct. phi_B = p9 R(9 works)+(1-p9) R(9 fails), with R(9 fails)=1-(1-p5p6)(1-p7p8), correct. R(9 works) fixed at t0014 = [1-(1-p5)(1-p7)]·[1-(1-p6)(1-p8)], correct. Card 0015 asks them to assemble phi(p) = phi_A·phi_B as one factored product, substituting the three correct pieces. Do not hand the assembled formula. After phi confirmed: make the plot (a figure, mine to produce), then (d)-(h).

## Open decisions

- Homework VI part (g) prints $p(t)=\lambda e^{-\lambda t}$. That gives $p(0)=0.01$ and decreases, so $r(p(t))$ stays far below $1/2$ and (h) has no solution. Likely intended $e^{-\lambda t}$. Confirm when reaching (g) rather than silently changing the sheet.

## Open decisions

- Homework VI part (g) prints $p(t)=\lambda e^{-\lambda t}$. That gives $p(0)=0.01$ and decreases, so $r(p(t))$ stays far below $1/2$ and (h) has no solution. Likely intended $e^{-\lambda t}$. Confirm when reaching (g) rather than silently changing the sheet.

## Done recently

Problem 1(b) closed at card 0009 and written into label 1 with (a) from t0008-r1 (handwritten/hw06-1.png); both PDFs built. Problem 1(a) closed and written up from t0005-r1. Problem 76 closed at card 0031, written up from t0002-r22 (handwritten/hw04-76.png). Problem 60 closed at card 0027: the system was theirs, the solving was arithmetic at their request, both parts in the SOLUTION 60 region; page t0002-r19 is handwritten/hw04-60b.png, and the part (a) page t0002-r17 is handwritten/hw04-60.png. Problem 52 closed at card 0021. Exercise 34 transcribed in full at card 0017; exercise 14 from t0002-r5, and its region keeps the four TikZ diagrams credited to DeepSeek. 5.2 closed at card 0005, written up from t0003-r3 (handwritten/hw05-5.2.png). 5.1 was written up from t0003-r1 (handwritten/hw05-5.1.png).
